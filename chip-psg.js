// SPDX-License-Identifier: GPL-3.0-only
// MDPlayer STBL449 Tables.PsgFNum, frmSN76489.SearchPSGNote and Game Gear pan.
import {volumeHistory} from './chip-envelope.js?v=studio-2'
const periods=[
  0x6ae,0x64e,0x5f4,0x59e,0x54e,0x502,0x4ba,0x476,0x436,0x3f8,0x3c0,0x38a,
  0x357,0x327,0x2fa,0x2cf,0x2a7,0x281,0x25d,0x23b,0x21b,0x1fc,0x1e0,0x1c5,
  0x1ac,0x194,0x17d,0x168,0x153,0x140,0x12e,0x11d,0x10d,0x0fe,0x0f0,0x0e3,
  0x0d6,0x0ca,0x0be,0x0b4,0x0aa,0x0a0,0x097,0x08f,0x087,0x07f,0x078,0x071,
  0x06b,0x065,0x05f,0x05a,0x055,0x050,0x04c,0x047,0x043,0x040,0x03c,0x039,
  0x035,0x032,0x030,0x02d,0x02a,0x028,0x026,0x024,0x022,0x020,0x01e,0x01c,
  0x01b,0x019,0x018,0x016,0x015,0x014,0x013,0x012,0x011,0x010,0x00f,0x00e,
  0x00d,0x00d,0x00c,0x00b,0x00b,0x00a,0x009,0x008,0x007,0x006,0x005,0x004
]
const keyFor=Uint8Array.from({length:1024},(_,period)=>{
  let key=0
  for (let n=1;n<periods.length;n++) {
    if(Math.abs(period-periods[n])<Math.abs(period-periods[key])) key=n
  }
  return key
})
const hex=(v,n)=>v.toString(16).toUpperCase().padStart(n,'0')

export function createPsg() {
  const reg=new Uint16Array([0,15,0,15,0,15,0,15])
  const levels=Array.from({length:4},()=>volumeHistory())
  let latch=0, stereo=255
  return {
    write(port,addr,value,sample=0) {
      if(port===1) { stereo=value;return }
      if(value&128) latch=(value>>4)&7
      if(latch&1) {
        reg[latch]=value&15
        levels[latch>>1].write(sample,1-reg[latch]/15)
      }
      else if(latch===6) reg[6]=value&7
      else if(value&128) reg[latch]=(reg[latch]&0x3f0)|(value&15)
      else reg[latch]=(reg[latch]&15)|((value&63)<<4)
    },
    read(sample=0) {
      return [0,1,2,3].map(i=>{
        const pan=(stereo>>i&1)|(stereo>>(i+3)&2)
        const vol=15-reg[2*i+1]
        const level=Math.floor(vol*19/15)
        const noise=i===3
        const rate=reg[6]&3
        const period=noise ? (rate===3 ? reg[4] : 16<<rate) : reg[i*2]
        const freq=hex(period,3)
        const mode=reg[6]&4?'WHITE':'PERIODIC'
        return {
          history:levels[i].read(sample),
          label:noise?'NOISE':'PSG'+(i+1),pan,panType:'binary',
          left:pan&2?level:0,right:pan&1?level:0,
          key:level && pan && period ? keyFor[period] : -1,
          freq,detail:noise ? mode+' '+(rate===3?'CH3':'DIV '+(16<<rate)) : 'FNUM '+freq+' VOL '+String(vol).padStart(2,'0'),
          params:['PERIOD '+freq+'  ATT '+hex(15-vol,1)+'  GG PAN '+hex(stereo,2),
            ...(noise ? ['MODE '+mode+'  RATE '+rate+'  CH3 '+hex(reg[4],3)] : [])]
        }
      })
    }
  }
}
