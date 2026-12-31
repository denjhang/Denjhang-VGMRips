// Display state for the archive's single-DMG VGM streams. Time is in VGM
// samples, independent of how much audio the worker has rendered ahead.
import {volumeHistory} from './chip-envelope.js?v=studio-2'
const rate = 44100
const bootWave = [0xac,0xdd,0xda,0x48,0x36,0x02,0xcf,0x16,0x2c,0x04,0xe5,0x2c,0xac,0xdd,0xda,0x48]

function parse(bytes,loopCount) {
  const view = new DataView(bytes.buffer,bytes.byteOffset,bytes.length)
  const u32 = offset => view.getUint32(offset,true)
  if (bytes.length<0x84 || u32(0)!==0x206d6756) throw new Error('Invalid VGM header')
  const start = 0x34 + u32(0x34)
  const end = u32(0x14) ? 0x14+u32(0x14) : bytes.length
  const clock = u32(0x80)
  if (start<0x84 || start>=end || end>bytes.length || (clock&0x7fffffff)!==4194304)
    throw new Error('Expected a single 4.194304 MHz Game Boy APU')
  // Compact index of writes. Never look for B3 bytes inside arguments or GD3.
  const loopStart = 0x1c + u32(0x1c)
  let repeat = loopCount===2 && loopStart>=start && loopStart<end && u32(0x20)>0
  const capacity = Math.floor((end-start+(repeat ? end-loopStart : 0))/3)
  const time = new Uint32Array(capacity), writes = new Uint16Array(capacity)
  let total=0, count=0
  for (let p=start; p<end;) {
    const cmd=bytes[p++]
    if (cmd===0x66) {
      // Continue the APU state and the sequencer clock across the loop.
      if (repeat) {
        repeat=false
        p=loopStart
        continue
      }
      return {time,writes,count,total,cgb:!!(clock&0x80000000)}
    }
    if (cmd===0xb3 && p+2<=end && bytes[p]<0x30) {
      time[count]=total
      writes[count++]=(bytes[p]<<8)|bytes[p+1]
      p+=2
    } else if (cmd===0x61 && p+2<=end) {
      total+=view.getUint16(p,true)
      p+=2
    } else if (cmd===0x62) total+=735
    else if (cmd===0x63) total+=882
    else if (cmd>=0x70 && cmd<=0x7f) total+=cmd-0x6f
    else throw new Error('Unexpected Game Boy VGM command')
    if (total>0xffffffff) throw new Error('VGM duration overflow')
  }
  throw new Error('Missing VGM end command')
}

function channel(len=0) {
  return {on:false,len,counting:false,freq:0,vol:0,env:false,envCount:0}
}

function clone(s) {
  return {...s,reg:s.reg.slice(),ch:s.ch.map(c=>({...c})),waveLevels:s.waveLevels.copy()}
}

// gb_mame exposes the raw, upward-counting length, not the remaining ticks.
function tickLength(s,i) {
  const c=s.ch[i]
  c.len=(c.len+1)&(i===2 ? 255 : 63)
  if (!c.len) c.on=c.counting=false
}

function sweep(s) {
  s.negated=!!(s.reg[0]&8)
  const delta=s.shadow>>(s.reg[0]&7)
  const next=s.shadow+(s.negated ? -delta : delta)
  if (next>2047) s.ch[0].on=false
  return next
}

function tickSweep(s) {
  s.sweepCount=(s.sweepCount-1)&7
  if (s.sweepCount) return
  s.sweepCount=(s.reg[0]>>4)&7
  if (!s.sweeping || !s.sweepCount) return
  const freq=sweep(s)
  if (s.ch[0].on && (s.reg[0]&7)) {
    s.ch[0].freq=s.shadow=freq
    s.reg[3]=freq&255
    s.reg[4]=(s.reg[4]&0xf8)|(freq>>8)
    sweep(s) // A second overflow check can shut off the new pitch immediately.
  }
}

function tickEnvelope(c,reg) {
  if (!c.env) return
  c.envCount=(c.envCount-1)&7
  if (c.envCount) return
  c.envCount=reg&7
  if (!c.envCount) return
  const vol=c.vol+((reg&8) ? 1 : -1)
  if (vol<0 || vol>15) c.env=false
  else c.vol=vol
}

function advance(s,sample) {
  if (!s.power) return
  // Absolute 512 Hz frame count avoids rounding drift over long songs.
  const target=Math.floor((sample-s.origin)*512/rate)
  while (s.ticks<target) {
    const step=s.ticks++&7
    if (step===2 || step===6) tickSweep(s)
    if (!(step&1)) {
      for (let i=0;i<4;i++) if (s.reg[i*5+4]&64) tickLength(s,i)
    } else if (step===7) {
      tickEnvelope(s.ch[0],s.reg[2])
      tickEnvelope(s.ch[1],s.reg[7])
      tickEnvelope(s.ch[3],s.reg[17])
    }
  }
}

function write(s,addr,v,sample) {
  const r=s.reg
  if (addr>=0x20) {
    // All seven packs write wave RAM with the wave channel stopped.
    r[addr]=v
    return
  }
  if (addr===0x16) {
    const power=!!(v&128)
    if (power===s.power) return
    s.power=power
    s.origin=sample
    s.ticks=0
    if (!power) {
      s.waveLevels.write(sample,0)
      r.fill(0,0,0x20)
      s.ch=s.ch.map(c=>channel(s.cgb ? 0 : c.len))
      s.sweeping=s.negated=false
      s.sweepCount=s.shadow=0
    }
    return
  }
  const i=Math.floor(addr/5), k=addr%5, c=s.ch[i]
  if (!s.power && (s.cgb || !c || k!==1)) return
  const old=r[addr]
  if (s.power) r[addr]=v
  if (!c) return
  const base=i*5
  if (k===0) {
    if (i===0 && (old&8) && !(v&8) && s.negated) c.on=false
    if (i===2 && !(v&128)) c.on=false
  } else if (k===1) {
    c.len=v&(i===2 ? 255 : 63)
    c.counting=true
    if (i!==2) c.duration=64-c.len
  } else if (k===2 && i===2) {
    s.waveLevels.write(sample,[0,1,0.5,0.25][(v>>5)&3])
  } else if (k===2 && i!==2) {
    c.vol=v>>4
    if (!(v&0xf8)) c.on=false
  } else if (k===3 && i<3 && !(i===0 && s.sweeping)) {
    c.freq=((r[base+4]&7)<<8)|v
  } else if (k===4) {
    if (i<3) c.freq=((v&7)<<8)|r[base+3]
    const extra=(v&64) && (s.ticks&1)
    if (extra && !(old&64) && c.counting) tickLength(s,i)
    if (!(v&128)) return
    c.counting=true
    c.on=i===2 ? !!(r[10]&128) : !!(r[base+2]&0xf8)
    if (i!==2) {
      c.env=true
      c.start=sample
      c.duration=64-c.len
      c.vol=r[base+2]>>4
      c.envCount=r[base+2]&7
    }
    if (i===0) {
      s.shadow=c.freq
      s.negated=false
      s.sweepCount=(r[0]>>4)&7
      s.sweeping=!!(r[0]&0x77)
      if (r[0]&7) sweep(s)
    }
    if (extra && !c.len) tickLength(s,i)
  }
}

function display(s,sample) {
  const r=s.reg
  const channels=s.ch.map((c,i)=>{
    const base=i*5, hi=r[base+4], env=i===2 ? 0 : r[base+2]
    return {
      ...(i===2 ? {history:s.waveLevels.read(sample)} : {
        envelope:{type:'dmg',initial:env>>4,start:c.start??-1,length:(hi&64)?c.duration??64:null}
      }),
      on:c.on, pan:((r[21]>>i)&1)|((r[21]>>(i+3))&2),
      freq:i===3 ? r[18]&7 : c.freq, cc:!!(hi&64), ini:!!(hi&128),
      envDir:!!(env&8), envSpd:env&7, envVol:c.vol, len:c.len,
      duty:i<2 ? r[base+1]>>6 : 0, sweepTime:i===0 ? (r[0]>>4)&7 : 0,
      sweepDec:i===0 && !!(r[0]&8), sweepShift:i===0 ? r[0]&7 : 0,
      level:i===2 ? (r[12]>>5)&3 : 0, poly:i===3 && !!(r[18]&8), pc:i===3 ? r[18]>>4 : 0
    }
  })
  const wave=new Uint8Array(32)
  for (let i=0;i<16;i++) {
    wave[2*i]=r[32+i]>>4
    wave[2*i+1]=r[32+i]&15
  }
  return {channels,wave}
}

function initialState(cgb) {
  const reg=new Uint8Array(48)
  for (let i=0;i<16;i++) reg[32+i]=cgb ? (i&1)*255 : bootWave[i]
  return {reg,cgb,ch:Array.from({length:4},()=>channel()),waveLevels:volumeHistory(),power:false,origin:0,ticks:0,
    sweeping:false,negated:false,sweepCount:0,shadow:0,pos:0,next:0}
}

// Mixed GBA streams interleave DMG writes and PCM commands. The shared VGM
// cursor handles waits, loops and mutually synchronized seeks in those files.
export function createDmgDevice(cgb) {
  const state=initialState(cgb)
  return {
    write:(_port,reg,value,sample)=>{
      if(reg>=48) return
      advance(state,sample)
      write(state,reg,value,sample)
    },
    read(sample) {
      advance(state,sample)
      return display(state,sample)
    }
  }
}

export function createDmgState(bytes,loopCount=1) {
  const {time,writes,count,total,cgb}=parse(bytes,loopCount)
  let s=initialState(cgb)
  // Save at most 128 intermediate states on demand, including sequencer phase.
  const stride=Math.max(rate*2,Math.ceil(total/128))
  const saved=[clone(s)]
  function move(target) {
    while (s.next<count && time[s.next]<=target) {
      const t=time[s.next], data=writes[s.next++]
      advance(s,t)
      write(s,data>>8,data&255,t)
    }
    advance(s,target)
    s.pos=target
  }
  return {
    at(sampleIndex) {
      const target=Math.min(total,Math.max(0,Math.floor(sampleIndex)||0))
      const index=Math.min(saved.length-1,Math.floor(target/stride))
      if (target<s.pos || saved[index].pos>s.pos) s=clone(saved[index])
      while (saved.length*stride<=target) {
        move(saved.length*stride)
        saved.push(clone(s))
      }
      move(target)
      return display(s,target)
    }
  }
}
