// SPDX-License-Identifier: GPL-3.0-only
// Read-only, single-channel piano roll adapted from VGM Studio.
export const keyWidth=width=>width<520?40:56
export const rulerHeight=22
const names=['C','C♯','D','D♯','E','F','F♯','G','G♯','A','A♯','B']
const pitch=key=>names[key%12]+(1+Math.floor(key/12))
const two=n=>String(n).padStart(2,'0')
function stamp(sample) {
  const ms=Math.round(sample*1000/44100)
  return two(Math.floor(ms/60000))+':'+two(Math.floor(ms/1000)%60)+'.'+String(ms%1000).padStart(3,'0')
}

export function drawRoll(canvas,{events,start,span,total,step,top,rowHeight,color,origin=0}) {
  const w=canvas.clientWidth,h=canvas.clientHeight,left=keyWidth(w)
  if(w<=left || h<=rulerHeight) return
  const ratio=Math.min(3,globalThis.window?.devicePixelRatio || 1)
  const width=Math.round(w*ratio),height=Math.round(h*ratio)
  if(canvas.width!==width) canvas.width=width
  if(canvas.height!==height) canvas.height=height
  const g=canvas.getContext('2d',{alpha:false})
  g.setTransform(width/w,0,0,height/h,0,0)
  const fill=(x,y,dx,dy,c)=>{
    if(dx<=0 || dy<=0) return
    g.fillStyle=c
    g.fillRect(x,y,dx,dy)
  }
  const label=(text,x,y,c)=>{
    g.fillStyle=c
    g.fillText(text,x,y)
  }
  fill(0,0,w,h,'#0e1013')
  if(!(span>0 && rowHeight>0 && step>0)) return
  const from=Math.max(0,start),to=Math.min(total,start+span)
  const scale=(w-left)/span
  const X=t=>left+(t-start)*scale
  const Y=k=>rulerHeight+(top-k)*rowHeight
  const first=Math.max(left,X(from)),last=Math.min(w,X(to))
  const drum=events.length && events.every(e=>e.key===-1)
  g.textBaseline='middle'
  g.textAlign='center'
  g.font='11px Consolas, monospace'

  // A fractional top shows part of the next higher key. Use the same
  // unrounded origin for both the keyboard and the note rectangles.
  const low=Math.max(0,Math.floor(top-(h-rulerHeight)/rowHeight)+1)
  for(let k=Math.min(96,Math.ceil(top));k>=low;k--) {
    const y=Y(k),a=Math.max(rulerHeight,y)
    const b=Math.min(h,y+rowHeight-Math.min(1,rowHeight*.2))
    const black=!drum && names[k%12].includes('♯')
    fill(first,a,last-first,b-a,black?'#14181d':'#1c2026')
    fill(0,a,left-2,b-a,drum?'#282f36':black?'#343943':'#b8c1cf')
    if(black) fill(0,a,left*.36,b-a,'#22262e')
    const center=y+rowHeight/2
    if(center>=rulerHeight+5 && center<=h-5 &&
        (drum?k===36:rowHeight>=11 || k%12===0 || k%12===7 && rowHeight>=4))
      label(drum?'Hit':pitch(k),left/2,center,black||drum?'#f1f6fc':'#17191c')
    if(!drum && k%12===0 && b<h) fill(first,b,last-first,1,'#404550')
  }
  fill(0,0,w,rulerHeight,'#181b21')
  g.font='10px Consolas, monospace'
  label('STEP',left/2,6,'#b8c1cf')
  label('TIME',left/2,16,'#8c95a1')
  if(to<=from) return

  // Grid positions always derive from the same beat origin. Decimate
  // subdivisions at wide zoom levels without moving the strong beats.
  const cell=step*scale
  let stride=1
  while(stride*cell<4) stride*=4
  let labelStride=stride,timeStride=stride
  while(labelStride*cell<14) labelStride*=4
  while(timeStride*cell<65) timeStride*=4
  const firstTick=Math.floor((from-origin)/(stride*step))
  const lastTick=Math.ceil((to-origin)/(stride*step))
  for(let tick=firstTick;tick<lastTick;tick++) {
    const i=tick*stride,t=origin+i*step,x=X(t)
    const strong=i%4===0,bar=i%16===0
    if(stride===1 && strong) {
      const a=Math.max(first,x)
      fill(a,rulerHeight,Math.min(last,x+cell)-a,h-rulerHeight,'#aabbcc18')
    }
    if(x>=first && x<last) {
      fill(x,rulerHeight,Math.min(1,last-x),h-rulerHeight,bar?'#616a76':strong?'#444e5b':'#0e1013')
      if(i%timeStride===0 && x+59<=w) label(stamp(t),x+30,16,'#8c95a1')
    }
    const center=x+cell*stride/2
    if(i%labelStride===0 && center>=first+6 && center<=last-6)
      label(String((i%16+16)%16+1),center,6,strong?'#eef1f3':'#8a939e')
  }
  if(last<w) fill(last,rulerHeight,w-last,h-rulerHeight,'#101114')

  g.font='11px Consolas, monospace'
  const pad=Math.min(1,rowHeight*.12)
  for(const event of events) {
    const hit=event.key===-1,key=hit?36:event.key
    const begin=Math.max(from,event.start),end=Math.min(to,event.end)
    if(!(end>begin && key>=0 && key<=96)) continue
    const y=Y(key),a=Math.max(rulerHeight,y+pad),b=Math.min(h,y+rowHeight-pad)
    if(b<=a) continue
    // Reserve the small gap only at a real note end, never at the
    // viewport edge of an already sounding note.
    const x=X(begin),right=X(end)
    const len=Math.min(last-x,Math.max(1,right-x-(event.end<=to?1:0)))
    fill(x,a,len,b-a,color)
    const shadow=Math.min(2,(b-a)*.2)
    fill(x,b-shadow,len,shadow,'#00000029')
    if(len>=28 && b-a>=10) label(hit?'Hit':pitch(key),x+len/2,(a+b)/2,'#152029')
  }
}
