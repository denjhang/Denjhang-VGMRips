// Display priority never changes the device order in the VGM or WASM scope buffers.
const priority=['YMF292 (SCSP)','C352','YMF278B','YM2608','YMZ280B','YMF262','YM2151',
  'YM2612','YM2203','YM3812','YM2413','PWM','DMG','SN76489','AY-3-8910']
const rank=name=>{
  const i=priority.indexOf(name.replace(/ ×2$/,'').replace(/^Game Boy DMG$/,'DMG'))
  return i<0 ? priority.length : i
}
export const chipOrder=(a,b)=>rank(a)-rank(b)
const dmgNames=['SQR1','SQR2','WAVE','NOISE']

export function channelRows(d,frame,showSplit=false) {
  const rows=frame.channels || frame
  const singleDigit=!rows.some(r=>/^FM[1-9]\d$/.test(r.label))
  const visible=[],extra=[]
  for (const [index,r] of rows.entries()) {
    const lane=d.base+index
    let label=frame.channels ? dmgNames[index] : r.label
    if(singleDigit) label=label.replace(/^FM0(\d)$/,'FM$1')
    if([15,32,39].includes(d.type)) label='PCM'+label
    const entry={r,label,index,lane}
    if(/^EX[234]$/.test(label)) {
      // Only split-mode rows have their own operator registers.
      if(r.params.length || showSplit) {
        if(!r.params.length) entry.inactive=true
        extra.push(entry)
      }
    } else visible.push(entry)
  }
  if(extra.length) visible.splice(3,0,...extra)
  return visible
}

export function mixer() {
  return {solo:-1,muted:new Set()}
}
export function toggleChannel(mix,lane,solo) {
  if(solo) {
    mix.solo=mix.solo===lane ? -1 : lane
    mix.muted.delete(lane)
  } else {
    if(mix.solo===lane) mix.solo=-1
    if(mix.muted.has(lane)) mix.muted.delete(lane)
    else mix.muted.add(lane)
  }
}
export function channelMask(mix) {
  const mask=[0,0]
  if(mix.solo>=0) {
    mask.fill(0xffffffff)
    mask[mix.solo>>>5]=~(1<<(mix.solo&31))>>>0
  } else for(const lane of mix.muted) mask[lane>>>5]=(mask[lane>>>5]|(1<<(lane&31)))>>>0
  return mask
}

// Keyboard raster and touch overlays share exactly the same coordinate system.
export function keyboardBox(narrow,dmg,count) {
  const width=narrow?336:dmg?460:528
  const step=narrow?54:22, top=narrow?20:12
  const height=top+step*count+(dmg?(narrow?138:34):0)
  return {width,height,step,top,y:i=>top+i*step+(narrow?8:7),
    buttons:i=>[narrow?48:25,top+i*step,narrow?58:44,narrow?32:21]}
}
