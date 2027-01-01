// VGM clock offsets, VGM device IDs and visual row counts. The order matches
// the archive's GD3 index and the WASM scope lane allocation.
const devices=[
  ['SN76489',0x0c,0,4],['YM2413',0x10,1,14],['YM2612',0x2c,2,9],['YM2151',0x30,3,8],
  ['YM2203',0x44,6,9],['YM2608',0x48,7,19],['YM3812',0x50,9,14],['YMF262',0x5c,12,23],
  ['YMF278B',0x60,13,47],['YMZ280B',0x68,15,8],['PWM',0x70,17,1],['AY-3-8910',0x74,18,3],
  ['DMG',0x80,19,4],['YMF292 (SCSP)',0xb8,32,32],['C352',0xdc,39,32],
  ['NES APU',0x84,20,5],['K051649',0x9c,25,5],['HuC6280',0xa4,27,6]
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
  // An extra clock entry can give the second chip its own clock and flags,
  // e.g. one SCC and one SCC+ in the same VGM.
  const second=[]
  if(extra && end+8<=start) {
    const offset=view.getUint32(end+4,true)
    const pos=end+4+offset
    if(offset && pos<start) {
      let p=pos+1
      for(let n=0;n<bytes[pos] && p+5<=start;n++,p+=5)
        second[bytes[p]]=view.getUint32(p+1,true)
    }
  }
  return layout((name,offset)=>offset+4<=end ? view.getUint32(offset,true) : 0,second)
}

export function idleLayout(chips) {
  const names=new Set(chips)
  if(names.has('YM2149')) names.add('AY-3-8910')
  const pair=names.has('SCC') && names.has('SCC+')
  if(pair) names.add('K051649 ×2')
  else if(names.has('SCC') || names.has('SCC+')) names.add('K051649')
  return layout(name=>{
    const raw=names.has(name+' ×2') ? 0x40000001 : names.has(name) ? 1 : 0
    if(name==='NES APU' && names.has('FDS')) return raw|0x80000000
    if(name==='K051649' && !pair && names.has('SCC+')) return raw|0x80000000
    return raw
  },pair?{25:0x80000001}:{})
}

function layout(clock,second) {
  const list=[]
  let base=0
  for(const [chip,offset,type,rows] of devices) {
    const raw=clock(chip,offset)
    if(!(raw&0x3fffffff)) continue
    const dual=!!(raw&0x40000000)
    for(let index=0;index<(dual?2:1);index++) {
      const value=index && second[type] || raw
      const flag=!!(value>>>31)
      const count=chip==='NES APU' && flag ? rows+1 : rows
      list.push({chip,type,index,base,count,clock:value&0x3fffffff,flag,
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
