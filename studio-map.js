// SPDX-License-Identifier: GPL-3.0-only
// Time and pitch coordinates follow the VGM Studio arrangement and piano roll.
export const colors=['#78e3c1','#79b7ff','#b49bff','#ffb477','#fb859b','#e6d27d','#71d6e7','#b1dc82','#ed91d8']
export const clamp=(n,lo,hi)=>Math.max(lo,Math.min(n,hi))
export const frameSamples=735
export const ruler=24
const intervals=[.01,.02,.05,.1,.2,.5,1,2,5,10,15,30,60,120,300,600,1200]
const pad=n=>String(n).padStart(2,'0')
export function stamp(sample,precision=false) {
  const centis=Math.round(sample/441)
  return pad(Math.floor(centis/6000))+':'+pad(Math.floor(centis/100)%60)+(precision?'.'+pad(centis%100):'')
}
export function zoomStart(left,oldSpan,newSpan,total,anchor) {
  const ratio=clamp((anchor-left)/oldSpan,0,1)
  return Math.round(clamp(left+ratio*(oldSpan-newSpan),0,total-newSpan))
}
export function pitchWindow(high,visible) {
  return clamp(high,Math.min(96,visible-1),96)
}
export function viewEvents(page,lane,from,span) {
  if(!page) return []
  const result=[]
  for(const e of page.lanes[lane]||[]) {
    const start=e.start+page.start,end=e.end+page.start
    if(start>=from+span) break
    if(end>from) result.push({start,end,key:e.key})
  }
  return result
}

// One byte per voice per 60 Hz frame. Blank = 0, unpitched hit = 255.
// Allocate in small chunks, even for a file with an implausibly long header.
const pageTicks=2048
export function scoreIndex() {
  const lanes=[]
  let until=0
  function append(page) {
    for(const [i,events] of page.lanes.entries()) {
      const lane=lanes[i]??={chunks:[],lo:Infinity,hi:-1}
      for(const {start,end,key} of events) {
        const last=Math.ceil((page.start+end)/frameSamples)
        for(let t=Math.floor((page.start+start)/frameSamples);t<last;) {
          const j=Math.floor(t/pageTicks)
          const values=lane.chunks[j]??=new Uint8Array(pageTicks)
          const next=Math.min(last,(j+1)*pageTicks)
          values.fill(key<0?255:key+1,t-j*pageTicks,next-j*pageTicks)
          t=next
        }
        if(key>=0) {
          lane.lo=Math.min(lane.lo,key)
          lane.hi=Math.max(lane.hi,key)
        }
      }
    }
    until=page.end
  }
  function each(i,from,to,visit) {
    const lane=lanes[i]
    if(!lane || from>=until) return
    const last=Math.ceil(Math.min(to,until)/frameSamples)
    let value=0,first
    for(let t=Math.floor(from/frameSamples);t<=last;t++) {
      const code=t===last?0:lane.chunks[Math.floor(t/pageTicks)]?.[t%pageTicks]||0
      if(code===value) continue
      if(value) visit(first,Math.min(t*frameSamples,until),value===255?-1:value-1)
      value=code
      first=t*frameSamples
    }
  }
  return {append,each,lanes,get until(){return until}}
}

export function drawMap(canvas,{score,entries,chosen,from,span,scroll,row,loop,step,origin=0}) {
  const w=canvas.clientWidth,h=canvas.clientHeight
  if(!w || !h || !span) return
  const ratio=Math.min(3,globalThis.window?.devicePixelRatio||1)
  if(canvas.width!==Math.round(w*ratio)) canvas.width=Math.round(w*ratio)
  if(canvas.height!==Math.round(h*ratio)) canvas.height=Math.round(h*ratio)
  const g=canvas.getContext('2d',{alpha:false})
  g.setTransform(canvas.width/w,0,0,canvas.height/h,0,0)
  const rect=(x,y,a,b,c)=>{g.fillStyle=c;g.fillRect(x,y,a,b)}
  const scale=w/span,xOf=s=>(s-from)*scale
  const interval=Math.round(44100*(intervals.find(n=>n*44100*scale>75)||1200))
  rect(0,0,w,h,'#13161b')
  rect(0,0,w,ruler,'#171a1f')
  g.font='11px Consolas, monospace'
  g.textBaseline='middle'
  for(let t=Math.floor(from/interval)*interval;t<from+span;t+=interval) {
    const x=Math.floor(xOf(t))
    rect(x,19,1,5,'#ffffff44')
    g.fillStyle='#a9b2bf'
    g.fillText(stamp(t,interval<44100),x+4,12)
    for(let j=1;j<4;j++) rect(Math.floor(xOf(t+j*interval/4)),20,1,4,'#ffffff30')
  }
  const yOf=i=>Math.round(ruler+i*row-scroll)
  g.save()
  g.beginPath()
  g.rect(0,ruler,w,h-ruler)
  g.clip()
  for(const [i,entry] of entries.entries()) {
    const y=yOf(i)
    rect(0,y,w,yOf(i+1)-y-1,chosen===entry.lane?entry.color+'16':i%2?'#181b20':'#15181e')
  }
  let beat=step*4
  while(beat*scale<5) beat*=4
  for(let n=Math.ceil((from-origin)/beat);origin+n*beat<from+span;n++)
    rect(Math.round(xOf(origin+n*beat)),ruler,1,h-ruler,n%4?'#ffffff10':'#ffffff2c')
  for(const [i,entry] of entries.entries()) {
    const y=yOf(i),voice=score.lanes[entry.lane]
    if(!voice || y+row<=ruler || y>=h) continue
    const {lo,hi}=voice
    g.globalAlpha=entry.quiet ? .2 : 1
    const height=clamp(row*.101,2.5,5)
    score.each(entry.lane,from,from+span,(start,end,key)=>{
      const dy=(key<0||hi===lo ? .5 : (hi-key)/(hi-lo))*(row-12)
      rect(xOf(start),Math.round(y+4+dy),Math.max(1,(end-start)*scale-.45),height,entry.color)
    })
  }
  g.globalAlpha=1
  if(loop>0) {
    const x=xOf(loop)
    rect(x,ruler,1,h-ruler,'#ffbc6c99')
    rect(x,ruler,6,4,'#ffbc6c')
  }
  g.restore()
}
