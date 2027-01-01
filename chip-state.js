import {readLayout,dataStart} from './chip-layout.js?v=keys-1'
import {create8Bit} from './chip-8bit.js?v=keys-1'
import {createDmgDevice} from './dmg-state.js?v=studio-2'
import {createFm} from './chip-fm.js?v=studio-2'
import {createOpl} from './chip-opl.js?v=studio-2'
import {createPcm} from './chip-pcm.js?v=studio-2'
import {createPsg} from './chip-psg.js?v=studio-2'
import {createScsp} from './chip-scsp.js?v=studio-2'

function device(d,b) {
  switch(d.chip) {
  case 'SN76489': return createPsg()
  case 'DMG': return createDmgDevice(d.flag)
  case 'NES APU': case 'K051649': case 'HuC6280':
    return create8Bit(d.chip,d.clock,d.flag)
  case 'YMF292 (SCSP)': return createScsp(d.clock)
  case 'C352': case 'YMZ280B': case 'PWM':
    return createPcm(d.chip,d.clock,{divider:b[0xd6],muteRear:d.flag})
  case 'YM2413': case 'YM3812': case 'YMF262': case 'YMF278B':
    return createOpl(d.chip,d.clock,{flag:d.flag})
  default: return createFm(d.chip,d.clock,{ayType:b[0x78],
    ayFlags:b[d.type===6?0x7a:d.type===7?0x7b:0x79]})
  }
}

export function idleFrames(layout,registers=false) {
  return layout.map(d=>{
    const state=device({...d,clock:4194304},[]).read(0)
    if(registers || !Array.isArray(state)) return state
    return state.map(row=>({...row,params:[],detail:'',freq:'',key:-1,pan:0,panLeft:0,
      panRight:0,rearPanLeft:0,rearPanRight:0,left:0,right:0,rearLeft:0,rearRight:0}))
  })
}

// Commands used by the archive, including the second set of FM write opcodes.
// Data banks are views over the original stream, never expanded into events.
const fmTypes=[-1,1,2,2,3,6,7,7,-1,-1,9,-1,-1,15,12,12]
export function createChipState(b) {
  const v=new DataView(b.buffer,b.byteOffset,b.length)
  const u=i=>v.getUint32(i,true)
  const start=dataStart(v)
  const end=u(20)?20+u(20):b.length
  if(end<=start || end>b.length) throw Error('Invalid VGM end')
  const loop=28+u(28)
  const hasLoop=loop>=start && loop<end && u(32)>0
  const total=u(24)+(hasLoop?u(32):0)
  const layout=readLayout(b)
  if(!layout.length) throw Error('Unsupported chip')
  let chips,slots,p,time,previous,second,done,banks,bankBase,pcm
  function reset() {
    chips=layout.map(d=>device(d,b))
    slots=[]
    layout.forEach((d,i)=>{ slots[d.type*2+d.index]=chips[i] })
    p=start
    previous=-1
    time=pcm=bankBase=0
    second=done=false
    banks=[]
  }
  reset()
  function send(type,instance,port,reg,value) {
    slots[type*2+instance]?.write(port,reg,value,time)
  }
  function step(target) {
    while(!done && time<=target && p<end) {
      const cmd=b[p++]
      if(cmd>=0x70 && cmd<=0x7f) time+=cmd-0x6f
      else if(cmd===0x61) { time+=v.getUint16(p,true);p+=2 }
      else if(cmd===0x62) time+=735
      else if(cmd===0x63) time+=882
      else if(cmd===0x66) {
        if(hasLoop && !second) { second=true;p=loop }
        else done=true
      } else if(cmd===0x67) {
        const size=u(p+2)&0x7fffffff
        if(b[p]!==0x66 || p+6+size>end) throw Error('Invalid VGM data block')
        if(b[p+1]===0 && !second) {
          banks.push({base:bankBase,data:b.subarray(p+6,p+6+size)})
          bankBase+=size
        }
        p+=6+size
      } else if(cmd===0x68) p+=11 // RAM upload. Slot control uses separate writes.
      else if(cmd===0xe0) { pcm=u(p);p+=4 }
      else if(cmd>=0x80 && cmd<=0x8f) {
        const bank=banks.length===1 ? banks[0] : banks.find(a=>pcm>=a.base && pcm<a.base+a.data.length)
        if(bank && pcm<bank.base+bank.data.length) send(2,0,0,0x2a,bank.data[pcm-bank.base])
        pcm++
        time+=cmd&15
      } else if(cmd===0x4f || cmd===0x50 || cmd===0x30 || cmd===0x3f) {
        send(0,cmd<0x40?1:0,(cmd&15)===15?1:0,0,b[p++])
      } else if((cmd>=0x51 && cmd<=0x5f) || (cmd>=0xa1 && cmd<=0xaf)) {
        const op=cmd&15
        send(fmTypes[op],cmd>=0xa1?1:0,op===3||op===7||op===15?1:0,b[p],b[p+1])
        p+=2
      } else if(cmd===0xa0 || cmd===0xb3) {
        send(cmd===0xa0?18:19,b[p]>>7,0,b[p]&127,b[p+1]);p+=2
      } else if(cmd===0xb4 || cmd===0xb9) {
        send(cmd===0xb4?20:27,b[p]>>7,0,b[p]&127,b[p+1]);p+=2
      } else if(cmd===0xb2) {
        send(17,b[p]>>7,0,b[p]>>4&7,v.getUint16(p)&4095);p+=2
      } else if(cmd===0xbc || cmd===0xc6) {
        // WonderSwan shares a stream with APU/FDS, SCC, AY and SCSP in RC666.
        p+=cmd===0xbc?2:3
      } else if(cmd===0xd0 || cmd===0xd2) {
        send(cmd===0xd0?13:25,b[p]>>7,b[p]&127,b[p+1],b[p+2]);p+=3
      } else if(cmd===0xe1 || cmd===0xc5) {
        send(cmd===0xe1?39:32,b[p]>>7,0,v.getUint16(p)&32767,cmd===0xe1?v.getUint16(p+2):b[p+2])
        p+=cmd===0xe1 ? 4 : 3
      } else throw Error('Unexpected VGM command '+cmd.toString(16))
    }
    if(p>end || (p===end && !done)) throw Error('Truncated VGM data')
  }
  return {layout,total,at(sample) {
    const target=Math.max(0,Math.min(total,Math.floor(sample)))
    if(target<previous) reset()
    step(target)
    previous=target
    return chips.map(c=>c.read(target))
  }}
}
