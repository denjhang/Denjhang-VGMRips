// SPDX-License-Identifier: GPL-3.0-only
// Register monitors for libvgm's NSFPlay, K051649 and MAME C6280 cores.
// Pitch is the base oscillator frequency. Sample and noise lanes have no key.
import {volumeHistory} from './chip-envelope.js?v=studio-2'

const hex=(v,n=2)=>v.toString(16).toUpperCase().padStart(n,'0')
const key=hz=>hz>0 ? Math.min(95,Math.max(0,Math.round(45+12*Math.log2(hz/440)))) : -1
const meter=level=>level>0 ? Math.max(1,Math.round(19*level)) : 0
const period12=(period,high,v)=>high ? (period&255)|((v&15)<<8) : (period&0xf00)|v
function mono(label,hz,level,history,sample) {
  const left=meter(level)
  return {label,key:level?key(hz):-1,left,right:left,panType:'none',pan:0,history:history.read(sample)}
}

export function create8Bit(chip,clock,flag=false) {
  switch(chip) {
  case 'K051649': return scc(clock,flag)
  case 'HuC6280': return huc(clock)
  case 'NES APU': return nes(clock,flag)
  default: throw Error('Unknown sound chip '+chip)
  }
}

function scc(clock,plus) {
  const voices=Array.from({length:5},()=>({
    period:0,volume:0,wave:new Int8Array(32),history:volumeHistory()
  }))
  let mask=0,test=0
  function level(c,i) {
    return (mask>>i&1) && c.period>8 ? c.volume/15 : 0
  }
  return {
    write(port,reg,v,sample=0) {
      if(port===0 || port===4) {
        if(test&64 || (!plus && test&128 && reg>=96)) return
        if(!plus && reg>=96) {
          voices[3].wave[reg&31]=voices[4].wave[reg&31]=v
        } else if(reg<160) voices[reg>>5].wave[reg&31]=v
        return
      }
      if(port===5) {test=v;return}
      if(port===3) {
        mask=v&31
        voices.forEach((c,i)=>c.history.write(sample,level(c,i)))
        return
      }
      const i=port===1?reg>>1:reg&7,c=voices[i]
      if(!c) return
      if(port===1) c.period=period12(c.period,reg&1,v)
      if(port===2) c.volume=v&15
      c.history.write(sample,level(c,i))
    },
    read(sample=0) {
      return voices.map((c,i)=>{
        // k051649_update increments twice per clock for a 32-step wave.
        const hz=clock/(16*(c.period+1)),freq=hex(c.period,3)
        return {...mono('WAVE'+(i+1),hz,level(c,i),c.history,sample),freq,
          wave:c.wave.slice(),detail:'FREQ '+freq+' VOL '+hex(c.volume,1),
          params:[(plus?'SCC+':'SCC')+' KEY '+hex(mask)+' TEST '+hex(test),
            'PERIOD '+freq+'  VOL '+hex(c.volume,1)]}
      })
    }
  }
}

// c6280_mame.c combines global balance, channel balance and channel volume
// in 1.5 dB steps. The last attenuation step disconnects that output.
const balance=[0,3,5,7,9,11,13,15,16,19,21,23,25,27,29,31]
const gain=Array.from({length:32},(_,i)=>i ? 10**((i-31)*1.5/20) : 0)
function huc(clock) {
  const voices=Array.from({length:6},()=>({
    period:0,ctrl:0,pan:0,noise:0,dda:0,index:0,wave:new Uint8Array(32),history:volumeHistory()
  }))
  let select=0,main=0,rate=0,lfo=0
  function update(c,i,sample) {
    const volume=c.ctrl&31
    c.mode=i>=4 && c.noise&128 ? 'NOISE' : c.ctrl&64 ? 'DDA' : i===1 && lfo&3 ? 'LFO' : 'WAVE'
    const on=(c.ctrl&128) && c.mode!=='LFO'
    const left=balance[main>>4]+balance[c.pan>>4]-31
    const right=balance[main&15]+balance[c.pan&15]-31
    c.left=on?gain[Math.max(0,volume+left-31)]:0
    c.right=on?gain[Math.max(0,volume+right-31)]:0
    c.history.write(sample,Math.max(c.left,c.right))
  }
  function refresh(sample) {
    voices.forEach((c,i)=>update(c,i,sample))
  }
  refresh(0)
  return {
    write(port,reg,v,sample=0) {
      const c=voices[select]
      reg&=15
      if(reg===0) {select=v&7;return}
      if(reg===1) {main=v;refresh(sample);return}
      if(reg===8) {rate=v;return}
      if(reg===9) {lfo=v;refresh(sample);return}
      if(!c) return
      if(reg===2 || reg===3) c.period=period12(c.period,reg&1,v)
      else if(reg===4) {
        if(c.ctrl&64 && !(v&64)) c.index=0
        c.ctrl=v
      } else if(reg===5) c.pan=v
      else if(reg===6) {
        if(c.ctrl&64) c.dda=v&31
        else {
          c.wave[c.index]=v&31
          if(!(c.ctrl&128)) c.index=(c.index+1)&31
        }
        return
      } else if(reg===7) c.noise=v
      update(c,select,sample)
    },
    read(sample=0) {
      return voices.map((c,i)=>{
        const freq=hex(c.period,3),volume=hex(c.ctrl&31),mode=c.mode
        const pitch=mode==='WAVE' && (c.left || c.right) ? key(clock/(32*(c.period||4096))) : -1
        const value=mode==='NOISE' ? hex(c.noise&31) : mode==='DDA' ? hex(c.dda) : freq
        return {label:'WAVE'+(i+1),key:pitch,freq,left:meter(c.left),right:meter(c.right),
          panType:'steps',pan:c.pan,panLeft:c.pan>>5,panRight:c.pan>>1&7,
          detail:mode+' '+value+' VOL '+volume,history:c.history.read(sample),wave:c.wave.slice(),
          params:['CTRL '+hex(c.ctrl)+' BAL '+hex(c.pan)+' MAIN '+hex(main),
            'PERIOD '+freq+' NOISE '+hex(c.noise)+' DDA '+hex(c.dda),
            'LFO '+hex(lfo)+' RATE '+hex(rate)]}
      })
    }
  }
}

const lengths=[10,254,20,2,40,4,80,6,160,8,60,10,14,12,26,14,
  12,16,24,18,48,20,96,22,192,24,72,26,16,28,32,30]
const duty=['12.5%','25%','50%','75%']
const names=['PULSE1','PULSE2','TRI','NOISE']

function nes(clock,withFds) {
  const pal=Math.abs(clock-1662607)<=1000
  const quarter=pal?8314:7458
  const dmcRates=pal ? [398,354,316,298,276,236,210,198,176,148,132,118,98,78,66,50]
    : [428,380,340,320,286,254,226,214,190,160,142,128,106,84,72,54]
  const reg=new Uint8Array(32)
  reg[21]=15
  const voices=names.map(()=>({length:0,period:0,env:0,divider:0,reload:false,
    sweep:1,sweepWrite:false,history:volumeHistory()}))
  const disk=withFds?fds(clock):null
  const dmc=volumeHistory()
  const toSample=cycles=>Math.ceil(cycles*44100/clock)
  let next=quarter,step=0,linear=0,cycles=0,bits=0,bitTimer=0,dacUntil=0

  function target(c,i) {
    const sw=reg[4*i+1],delta=c.period>>(sw&7)
    return sw&8 ? c.period-delta-(i===0?1:0) : c.period+delta
  }
  function volume(c,i) {
    if(!c.length) return 0
    if(i===2) return linear && c.period ? 15 : 0
    if(i<2 && (c.period<8 || target(c,i)>=2048)) return 0
    const ctrl=reg[i*4]
    return ctrl&16 ? ctrl&15 : c.env
  }
  function record(sample) {
    for(let i=0;i<4;i++) {
      const c=voices[i]
      c.history.write(sample,volume(c,i)/15)
    }
  }
  // Frame counter in CPU cycles so sequential playback, score construction
  // and a seek straight to a sample all observe the same envelope phase.
  function tick(s,sample) {
    if(s===4) return
    for(let i=0;i<4;i++) {
      const c=voices[i],ctrl=reg[i*4]
      if(i===2) {
        linear=c.reload ? ctrl&127 : Math.max(0,linear-1)
        if(!(ctrl&128)) c.reload=false
      } else if(c.reload) {
        c.reload=false
        c.env=15
        c.divider=0
      } else if(++c.divider>(ctrl&15)) {
        c.divider=0
        if(c.env) c.env--
        else if(ctrl&32) c.env=15
      }
      if(s&1) continue
      if(c.length && !(ctrl&(i===2?128:32))) c.length--
      const sw=reg[i*4+1]
      if(i<2 && sw&128) {
        const reload=((sw>>4)&7)+1
        if(--c.sweep<=0) {
          if(c.period>=8 && target(c,i)<2048 && (sw&7)) c.period=Math.max(0,target(c,i))
          c.sweep=reload
        }
        if(c.sweepWrite) {c.sweep=reload;c.sweepWrite=false}
      }
    }
    record(sample)
  }
  // DPCM has no pitch or volume register. Display sample playback activity
  // from the byte count and rate, plus one column for direct DAC changes.
  const bitCount=()=>((reg[19]<<4)+1)*8
  const dmcLevel=sample=>bits ? 1 : sample<dacUntil ? (reg[17]&127)/127 : 0
  function advance(sample) {
    const end=Math.floor(sample*clock/44100)
    while(next<=end) {
      tick(step,toSample(next))
      if(++step>=(reg[23]&128?5:4)) step=0
      next+=quarter
    }
    if(bits) {
      const rate=dmcRates[reg[16]&15],time=bitTimer+end-cycles
      const played=Math.floor(time/rate)
      bitTimer=time%rate
      if(played<bits) bits-=played
      else if(reg[16]&64) bits=bitCount()-(played-bits)%bitCount()
      else {
        const stop=toSample(end-time+bits*rate)
        bits=0
        dmc.write(stop,dmcLevel(stop))
      }
    }
    if(dacUntil && sample>=dacUntil) {
      if(!bits) dmc.write(dacUntil,0)
      dacUntil=0
    }
    disk?.advance(end)
    cycles=end
  }
  return {
    write(port,addr,v,sample=0) {
      advance(sample)
      if(addr>=32) {disk?.write(addr,v,sample);return}
      if(addr===17 && (reg[17]&127)!==(v&127)) dacUntil=sample+735
      reg[addr]=v
      if(addr<16) {
        const i=addr>>2,c=voices[i]
        if((addr&3)===1 && i<2) c.sweepWrite=true
        if((addr&3)===2 && i<3) c.period=(c.period&0x700)|v
        if((addr&3)===3) {
          if(i<3) c.period=(c.period&255)|((v&7)<<8)
          if(reg[21]>>i&1) c.length=lengths[v>>3]
          c.reload=true
        }
      } else if(addr===21) {
        for(let i=0;i<4;i++) if(!(v>>i&1)) voices[i].length=0
        if(!(v&16)) bits=0
        else if(!bits) {bits=bitCount();bitTimer=0}
      } else if(addr===23) {
        next=cycles+quarter
        step=1
        if(v&128) tick(0,sample)
      }
      record(sample)
      dmc.write(sample,dmcLevel(sample))
    },
    read(sample=0) {
      advance(sample)
      const rows=voices.map((c,i)=>{
        const vol=volume(c,i),ctrl=reg[i*4],freq=i===3?hex(reg[14]&15):hex(c.period,3)
        const hz=i===3?0:clock/((i===2?32:16)*(c.period+1))
        const detail=i===3 ? (reg[14]&128?'SHORT ':'LONG ')+freq+' VOL '+hex(vol,1)
          : i===2 ? 'TRI '+freq+' LIN '+hex(linear)
          : duty[ctrl>>6]+' '+freq+' VOL '+hex(vol,1)
        return {...mono(names[i],hz,vol/15,c.history,sample),freq,detail,
          params:['CTRL '+hex(ctrl)+' LEN '+hex(c.length)+' VOL '+hex(vol,1),
            i<2?'SWEEP '+hex(reg[i*4+1])+' PERIOD '+freq:i===2?'LINEAR '+hex(linear):'NOISE '+hex(reg[14])]}
      })
      const rate=dmcRates[reg[16]&15]
      rows.push({...mono('DPCM',0,dmcLevel(sample),dmc,sample),freq:hex(reg[16]&15),
        detail:(bits?'PLAY ':'DAC ')+hex(reg[17]&127)+' RATE '+hex(reg[16]&15),
        params:['ADDR '+hex(0xc000|(reg[18]<<6),4)+' LEN '+hex(bitCount()/8,3),
          'CTRL '+hex(reg[16])+' '+Math.round(clock/rate)+' HZ']})
      if(disk) rows.push(disk.read(sample))
      return rows
    }
  }
}

// The VGM B4 command maps $4080..$408A to $20..$2A and $4023 to $3F.
// Use the carrier register for the keyboard, even when modulation is on.
function fds(clock) {
  const reg=new Uint8Array(11),wave=new Uint8Array(64),history=volumeHistory()
  reg[0]=reg[3]=reg[4]=reg[7]=128
  reg[10]=232
  let enabled=true,volume=0,timer=0,cycles=0
  const frequency=()=>reg[2]|((reg[3]&15)<<8)
  const level=()=>((reg[3]|reg[9])&128 || !frequency()) ? 0 :
    Math.min(volume,32)/32*2/(2+(reg[9]&3))
  return {
    advance(end) {
      if(!(reg[0]&128) && !(reg[3]&192) && reg[10]) {
        const period=8*((reg[0]&63)+1)*reg[10]
        timer+=end-cycles
        while(timer>=period) {
          if(reg[0]&64 ? volume>=32 : volume===0) {timer%=period;break}
          timer-=period
          volume+=reg[0]&64?1:-1
          history.write(Math.ceil((end-timer)*44100/clock),level())
        }
      }
      cycles=end
    },
    write(addr,v,sample) {
      if(addr===63) {enabled=!!(v&2);return}
      if(!enabled) return
      if(addr>=64) {
        if(reg[9]&128) wave[addr-64]=v&63
        return
      }
      const i=addr-32
      reg[i]=v
      if(i===0 || i===10 || (i===3 && v&64)) timer=0
      if(i===0 && v&128) volume=v&63
      history.write(sample,level())
    },
    read(sample) {
      const freq=hex(frequency(),3)
      return {...mono('FDS',frequency()*clock/4194304,level(),history,sample),freq,
        wave:wave.slice(),detail:'FREQ '+freq+' VOL '+hex(volume),
        params:['ENV '+hex(reg[0])+' MASTER '+hex(reg[9]),'MOD '+hex(reg[4])+' RATE '+hex(reg[10])]}
    }
  }
}
