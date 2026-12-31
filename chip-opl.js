// Register displays following the OPL forms in MDPlayer. Meters indicate
// key attacks and total levels, not measured audio amplitudes.
const fmOrder = [0,3,1,4,2,5,6,7,8]
const rhythm = ['BD','SD','TOM','CYM','HH']
const drumTL = [0x53,0x54,0x52,0x55,0x51]
const drumVol = [0x36,0x37,0x38,0x38,0x37]
const slot = [0,1,2,8,9,10,16,17,18]
const carriers = [[3],[1,3],[0,3],[0,2,3]]
const hex = n => n.toString(16).toUpperCase().padStart(3,'0')
const num = n => String(n).padStart(2,'0')
const bit = (n,i) => (n>>i)&1
const binaryPan = v => bit(v,4)*2 + bit(v,5)
const panStep = v => v ? 1+(v>>2) : 0
const mono = {panType:'none',pan:0}

// MDPlayer Common.searchSegaPCMNote compares distances in linear pitch.
// The keyboard has 96 keys for FM and 180 for the OPL4 wave slots.
const fmPitches = Array.from({length:96},(_,i)=>2**((i-48)/12))
// Tables.pcmpitchTbl rounds the eighth semitone to 602 rather than 601.
const pcmPitches = [0,61,125,194,266,343,424,510,602,698,801,909]
function nearest(pitches,value) {
  let lo=0, hi=pitches.length-1
  while (lo<hi) {
    const mid=(lo+hi)>>1
    if (value*2>pitches[mid]+pitches[mid+1]) lo=mid+1
    else hi=mid
  }
  return lo
}
function fmKey(opll,stereo,clock,fnum,block) {
  if (!fnum) return -1
  if (!opll && !stereo) return nearest(fmPitches,fnum*clock*2**block/(72*524288*523.3))
  const n=nearest(fmPitches,fnum/(opll?172:344))+(block-4)*12
  return n>=0 && n<96 ? n : -1
}

function operator(role,mode,ad,sr,kl,tl,wave) {
  return role+' AR'+(ad>>4)+' DR'+(ad&15)+' SL'+(sr>>4)+' RR'+(sr&15)+
    ' KL'+kl+' TL'+tl+' MT'+(mode&15)+' AM'+bit(mode,7)+' VB'+bit(mode,6)+
    ' EG'+bit(mode,5)+' KR'+bit(mode,4)+' WS'+wave
}

function oplOperator(r,index,carrier,stereo) {
  const level=r[0x40+index]
  return operator(carrier?'C':'M',r[0x20+index],r[0x60+index],r[0x80+index],
    level>>6,level&63,r[0xe0+index]&(stereo?7:3))
}

// Carrier envelope settings only, in the active libvgm MAME instrument
// order (ym2413.c instable / opll_vrc7tone.h). The top bit is EGT,
// followed by four nibbles AR DR SL RR. Patch zero is always writable.
const opllEg=[0,0x17817,0xf713,0xf423,0x16427,0x17518,0x17113,0x18017,
  0x17007,0x16517,0x1f007,0xa422,0xf812,0xf444,0x92f3,0xf413]
const vrc7Eg=[0,0x18127,0xf612,0xb212,0x16427,0x17628,0xe2f4,0x18107,
  0x17217,0x7301,0xa502,0xf812,0x17416,0x9502,0x1c0f6,0x1d506]
const drumEg=[0xf86d,0xd8f8,0xf849,0xba55,0xd8f9]

function oplEnvelope(mode,ad,sr,tl,opll=false,sustain=false) {
  const sl=sr>>4, rr=sr&15
  return {tl,maxTl:opll?15:63,maxRate:15,ar:ad>>4,dr:ad&15,sl,hold:!!(mode&32),
    d2r:rr*2,rr:sustain?5:rr,knee:opll?sl*8/255:(sl===15?1:sl/32)}
}

function opllEnvelope(preset,tl,sustain) {
  return oplEnvelope(preset>>11,preset>>8&255,preset&255,tl,true,sustain)
}

function oplSlot(r,id) {
  return oplEnvelope(r[0x20+id],r[0x60+id],r[0x80+id],r[0x40+id]&63)
}

function userPatch(r) {
  return [
    'USER TL'+(r[2]&63)+' FB'+(r[3]&7)+' DM'+bit(r[3],3)+' DC'+bit(r[3],4),
    operator('M',r[0],r[4],r[6],r[2]>>6,r[2]&63,bit(r[3],3)),
    operator('C',r[1],r[5],r[7],r[3]>>6,'--',bit(r[3],4))
  ]
}

function mixer(r) {
  return 'FM MIX L'+(r[0xf8]&7)+' R'+((r[0xf8]>>3)&7)+
    ' PCM MIX L'+(r[0xf9]&7)+' R'+((r[0xf9]>>3)&7)
}

export function createOpl(chip,clock,options={}) {
  const opll=chip==='YM2413', opl4=chip==='YMF278B', stereo=opl4 || chip==='YMF262'
  if (!opll && !stereo && chip!=='YM3812') throw new Error('Unsupported OPL chip: '+chip)
  const ports=Array.from({length:opl4?3:stereo?2:1},()=>new Uint8Array(256))
  const rhythmReg=opll ? 0x0e : 0xbd
  // Index meters by hardware channel, independent of the visual row order.
  const attacks=new Float64Array(47).fill(-Infinity)
  // Legato pitch updates refresh the level meter, but leave key-on time intact.
  const starts=new Float64Array(47).fill(-1)
  let position=0
  function meter(index,level) {
    // One display step per 60 Hz tick, independent of read frequency or seeks.
    return Math.max(0,Math.floor(level)-Math.floor(Math.max(0,position-attacks[index])/735))
  }

  function write(port,reg,value,sample=0) {
    const r=ports[port]
    if (!r) return
    const old=r[reg]
    r[reg]=value
    if (port===2) {
      if (reg>=0x68 && reg<0x80 && (value&128)) {
        attacks[23+reg-0x68]=sample
        if (!(old&128)) starts[23+reg-0x68]=sample
      }
      // Loading a wave while the key is held also retriggers OPL4 PCM.
      if (reg>=8 && reg<0x20 && (r[reg-8+0x68]&128)) starts[23+reg-8]=sample
      return
    }
    if (port===0 && reg===rhythmReg) {
      const prev=(old&32)?old:0
      const rising=(value&32)?value&~prev:0
      for (let i=0;i<5;i++) if (rising&(16>>i)) attacks[18+i]=starts[18+i]=sample
      return
    }
    const high=opll ? 0x20 : 0xb0, gate=opll ? 16 : 32
    if (reg>=high && reg<high+9 && (value&gate) && !(old&gate)) {
      attacks[port*9+reg-high]=starts[port*9+reg-high]=sample
    } else if (stereo && old!==value && reg>=0xa0 && reg<=0xb8 && (reg&15)<9) {
      const ch=reg&15, hi=r[0xb0+ch]
      if (!(hi&32)) return
      const lo=r[0xa0+ch], prevHi=reg>=0xb0?old:hi, prevLo=reg<0xb0?old:lo
      const note=(a,b)=>fmKey(false,true,clock,a|((b&3)<<8),(b>>2)&7)
      if (note(lo,hi)!==note(prevLo,prevHi)) attacks[port*9+ch]=sample
    }
  }

  function opllRow(ch) {
    const r=ports[0], hi=r[0x20+ch], patch=r[0x30+ch]>>4, vol=r[0x30+ch]&15
    const fnum=r[0x10+ch]|((hi&1)<<8), block=(hi>>1)&7
    const drums=ch>=6 && !!(r[14]&32), on=!drums && !!(hi&16)
    const level=drums?0:meter(ch,19-vol)
    const params=['INST '+patch+' SUS '+bit(hi,5)+' KON '+bit(hi,4)+' VOL '+vol+' BL '+block+' FNUM '+hex(fnum)]
    if (!ch || !patch) params.push(...userPatch(r))
    const sus=!!(hi&32)
    const op=patch ? opllEnvelope((options.flag?vrc7Eg:opllEg)[patch],vol,sus) :
      oplEnvelope(r[1],r[5],r[7],vol,true,sus)
    op.start=starts[ch]
    return {label:'FM'+num(ch+1),...mono,key:on?fmKey(true,false,clock,fnum,block):-1,
      envelope:drums?null:{ops:[op]},
      left:level,right:level,freq:hex(fnum),detail:'I'+num(patch)+' V'+num(vol)+' B'+block+' S'+bit(hi,5),params}
  }

  function fmRow(port,ch) {
    const r=ports[port], n=port*9+ch, hi=r[0xb0+ch], config=r[0xc0+ch]
    const fnum=r[0xa0+ch]|((hi&3)<<8), block=(hi>>2)&7, fb=(config>>1)&7, cn=config&1
    const drums=port===0 && ch>=6 && !!(r[0xbd]&32)
    const four=stereo && ch<6 && !!(ports[1][4]&(1<<(3*port+ch%3)))
    const attached=four && ch>=3
    const base=attached?ch-3:ch
    const alg=four ? 2*(r[0xc0+base]&1)+(r[0xc3+base]&1) : cn
    const outputs=four ? carriers[alg] : cn ? [0,1] : [1]
    const ops=[slot[base],slot[base]+3]
    if (four) ops.push(slot[base+3],slot[base+3]+3)
    const tl=Math.min(...outputs.map(i=>r[0x40+ops[i]]&63))
    const level=attached || drums ? 0 : meter(n,19*(64-tl)/64)
    const pan=stereo ? binaryPan(config) : 3
    const on=!attached && !drums && !!(hi&32)
    const params=['BL '+block+' FNUM '+hex(fnum)+' CN '+cn+' FB '+fb+' KON '+bit(hi,5)+' TL '+tl]
    if (four) params.push('4OP FM'+num(port*9+base+1)+' + FM'+num(port*9+base+4)+' ALG '+alg+(attached?' SUB':' MAIN'))
    for (let i=0;i<ops.length;i++) params.push(oplOperator(r,ops[i],outputs.includes(i),stereo))
    const flags=ports[0][0xbd]
    params.push('DA '+bit(flags,7)+' DV '+bit(flags,6)+' RHY '+bit(flags,5)+
      (stereo?' NEW '+bit(ports[1][5],0)+' OUT ABCD '+(config>>4).toString(2).padStart(4,'0').split('').reverse().join(''):''))
    if (opl4) params.push(mixer(ports[2]))
    const envelopes=ops.map(id=>oplSlot(r,id))
    for(const op of envelopes) op.start=starts[port*9+base]
    const preferred=outputs.find(i=>envelopes[i].tl===tl)
    return {label:'FM'+num(n+1),...(stereo?{panType:'binary',pan}:mono),
      envelope:drums||attached?null:{ops:envelopes,preferred},
      key:on?fmKey(false,stereo,clock||3579545,fnum,block):-1,
      left:(pan&2)?level:0,right:(pan&1)?level:0,freq:hex(fnum),
      detail:'B'+block+' C'+cn+' F'+fb+' T'+num(tl)+(four?' 4OP':''),params}
  }

  function drumRow(i) {
    const r=ports[0], flags=r[rhythmReg]
    const tl=opll ? (r[drumVol[i]]>>((i===2 || i===4)?4:0))&15 : r[drumTL[i]]&63
    const level=(flags&32)?meter(18+i,19-(opll?tl:tl>>2)):0
    const detail='RHY '+bit(flags,5)+' TL '+num(tl)
    const op=opll?opllEnvelope(drumEg[i],tl,false):oplSlot(r,drumTL[i]-0x40)
    op.start=starts[18+i]
    return {label:rhythm[i],...mono,key:-1,left:level,right:level,freq:'',detail,
      envelope:flags&32?{ops:[op]}:null,
      params:[detail+' KON '+bit(flags,4-i)+(opll?'':' DA '+bit(flags,7)+' DV '+bit(flags,6))]}
  }

  function pcmRow(i) {
    const r=ports[2], pitch=r[0x20+i], hi=r[0x38+i], volume=r[0x50+i], ctrl=r[0x68+i]
    const wave=r[8+i]|((pitch&1)<<8), fnum=(pitch>>1)|((hi&7)<<7), oct=hi>>4
    const tl=volume>>1, pan=ctrl&15
    // frmYMF278B converts the signed pan nibble to two independent levels.
    // PanType2 then selects a 4 x 8 sprite for each half of the indicator.
    const l=pan===8?0:pan<8?15-2*pan:15
    const rr=pan===8?0:pan>8?2*pan-18:15
    const note=(((oct+7)&15)*12)+nearest(pcmPitches,fnum)-5
    const rawKey=(ctrl&128) && note>=0 && note<180 ? note : -1
    const lfo=r[0x80+i], attack=r[0x98+i], decay=r[0xb0+i], release=r[0xc8+i]
    const dl=decay>>4
    return {label:'PCM'+num(i+1),panType:'steps',pan,panLeft:panStep(l),panRight:panStep(rr),
      envelope:{ops:[{tl,start:starts[23+i],maxRate:15,ar:attack>>4,dr:attack&15,d2r:decay&15,
        sl:dl,rr:release&15,knee:dl===15?1:dl*32/640}]},
      rawKey,key:rawKey<96?rawKey:84+rawKey%12,
      left:meter(23+i,(127-tl)*l/96),right:meter(23+i,(127-tl)*rr/96),
      freq:hex(fnum),detail:'W'+String(wave).padStart(3,'0')+' O'+num(oct)+' T'+String(tl).padStart(3,'0'),
      params:[
        'WV '+wave+' OCT '+oct+' FNUM '+hex(fnum)+' TL '+tl+' PAN '+pan+' KON '+bit(ctrl,7),
        'AR '+(attack>>4)+' D1 '+(attack&15)+' DL '+(decay>>4)+' D2 '+(decay&15)+' RC '+(release>>4)+' RR '+(release&15),
        'AM '+(r[0xe0+i]&7)+' VB '+(lfo&7)+' LFO '+((lfo>>3)&7)+' RV '+bit(hi,3)+' LD '+(volume&1)+
          ' DAMP '+bit(ctrl,6)+' RST '+bit(ctrl,5)+' DO '+bit(ctrl,4),
        mixer(r)
      ]}
  }

  return {write,read(sample=0) {
    position=sample
    const rows=[]
    for (let ch=0;ch<(stereo?18:9);ch++) {
      rows.push(opll?opllRow(ch):fmRow(Math.floor(ch/9),stereo?fmOrder[ch%9]:ch))
    }
    for (let i=0;i<5;i++) rows.push(drumRow(i))
    if (opl4) for (let i=0;i<24;i++) rows.push(pcmRow(i))
    return rows
  }}
}
