// VGM clock offsets, VGM device IDs and visual row counts. The order matches
// the archive's GD3 index and the WASM scope lane allocation.
const devices=[
  ['SN76489',0x0c,0,4],['YM2413',0x10,1,14],['YM2612',0x2c,2,9],['YM2151',0x30,3,8],
  ['YM2203',0x44,6,9],['YM2608',0x48,7,19],['YM3812',0x50,9,14],['YMF262',0x5c,12,23],
  ['YMF278B',0x60,13,47],['YMZ280B',0x68,15,8],['PWM',0x70,17,1],['AY-3-8910',0x74,18,3],
  ['DMG',0x80,19,4],['YMF292 (SCSP)',0xb8,32,32],['C352',0xdc,39,32]
]
export const scopeWidth=64, scopeStep=735

export function dataStart(view) {
  const u=i=>view.getUint32(i,true)
  if(view.byteLength<64 || u(0)!==0x206d6756) throw Error('Invalid VGM header')
  const start=u(8)>=0x150 && u(52) ? 52+u(52) : 64
  if(start<64 || start>=view.byteLength) throw Error('Invalid VGM data offset')
  return start
}

export function readLayout(bytes) {
  const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.length)
  const start=dataStart(view)
  const extra=start>=0xc0 ? view.getUint32(0xbc,true) : 0
  const end=extra ? Math.min(start,0xbc+extra) : start
  return layout((name,offset)=>offset+4<=end ? view.getUint32(offset,true) : 0)
}

export function idleLayout(chips) {
  return layout(name=>chips.includes(name+' ×2') ? 0x40000001 : chips.includes(name) ? 1 : 0)
}

function layout(clock) {
  const list=[]
  let base=0
  for(const [chip,offset,type,count] of devices) {
    const raw=clock(chip,offset)
    if(!(raw&0x3fffffff)) continue
    const dual=!!(raw&0x40000000)
    for(let index=0;index<(dual?2:1);index++) {
      list.push({chip,type,index,base,count,clock:raw&0x3fffffff,flag:!!(raw>>>31),
        title:chip+(dual?' #'+(index+1):'')})
      base+=count
    }
  }
  return list
}

export function configureScopes(lib,bytes) {
  if (!lib._scope_config) return 0
  const list=readLayout(bytes)
  const n=list.reduce((sum,d)=>sum+d.count,0)
  if (n>64) return 0
  for (const d of list) lib._scope_config(d.type,d.index,d.base,d.count)
  return n*scopeWidth
}
