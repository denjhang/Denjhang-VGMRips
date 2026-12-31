// SPDX-License-Identifier: GPL-3.0-only
// Read-only adaptation of the VGM Studio composer rack and 16-step piano roll.
import {channelReadout,noteNames} from './dmg-panel.js?v=mix-1'

const colors=['#78e3c1','#79b7ff','#b49bff','#ffb477','#fb859b','#e6d27d','#71d6e7','#b1dc82','#ed91d8']
const pitch=k=>k<0?'Hit':noteNames[k%12].trim().replace('#','♯')+(1+Math.floor(k/12))
const widthInSteps=16
const ticks=735 // One analysis frame at 60 Hz. The playhead stays in VGM sample time.

export function studioPage(state,sample,span) {
  const start=Math.floor(Math.min(sample,Math.max(0,state.total-1))/span)*span
  const end=Math.min(start+span,state.total)
  const lanes=Array.from({length:state.layout.reduce((n,d)=>n+d.count,0)},()=>[])
  for(let t=start;t<end;t+=ticks) {
    const frames=state.at(t)
    for(const [i,d] of state.layout.entries()) {
      const f=frames[i]
      const rows=f.channels || f
      for(let j=0;j<rows.length;j++) {
        const r=f.channels?channelReadout(rows[j],j):rows[j]
        if(!(r.key>=0 || r.left || r.right || r.rearLeft || r.rearRight)) continue
        const key=r.key>=0?r.key:-1
        const events=lanes[d.base+j]
        const prev=events[events.length-1]
        const stop=Math.min(end,t+ticks)-start
        if(prev && prev.key===key && prev.end===t-start) prev.end=stop
        else events.push({start:t-start,end:stop,key})
      }
    }
  }
  return {start,end,span,lanes}
}

export function topKey(events,time,previous) {
  let lo=Infinity,hi=-1,focus
  for(const event of events) if(event.key>=0) {
    lo=Math.min(lo,event.key)
    hi=Math.max(hi,event.key)
    if(event.start<=time || focus==null) focus=event.key
  }
  if(hi<0) return previous??43
  if(hi-lo<=15) return Math.max(15,Math.min(96,Math.floor((lo+hi+16)/2)))
  if(previous!=null && focus<=previous && focus>previous-16) return previous
  return Math.max(15,Math.min(96,focus+7))
}

function drawGrid(canvas,page,events,top,color) {
  const w=canvas.clientWidth,h=canvas.clientHeight
  if(!w || !h) return
  const ratio=Math.min(3,window.devicePixelRatio||1)
  canvas.width=Math.round(w*ratio)
  canvas.height=Math.round(h*ratio)
  const g=canvas.getContext('2d',{alpha:false})
  g.scale(canvas.width/w,canvas.height/h)
  const left=w<520?40:56, cw=(w-left)/16, rh=(h-22)/16
  const fill=(x,y,w,h,c)=>{g.fillStyle=c;g.fillRect(x,y,w,h)}
  const label=(text,x,y,c)=>{g.fillStyle=c;g.fillText(text,x,y)}
  const step=page.span/widthInSteps
  const drum=events.length && events.every(e=>e.key<0)
  g.font='11px Consolas, monospace'
  g.textBaseline='middle'
  g.textAlign='center'
  fill(0,0,w,h,'#0e1013')
  label('STEP',left/2,11,'#b8c1cf')
  for(let j=0;j<16;j++) {
    const key=top-j,y=22+rh*j,black=!drum && pitch(key).includes('♯')
    fill(0,y,left-1,rh-1,drum?'#282f36':black?'#333943':'#b8c1cf')
    label(drum?(j===7?'Hit':''):pitch(key),left/2,y+rh/2,black||drum?'#eee':'#17191c')
    for(let i=0;i<16;i++) {
      const x=left+i*cw
      if(j===0) label(i+1,x+cw/2,11,i%4?'#8a939e':'#eef1f3')
      fill(x,y,cw-1,rh-1,i*step>=page.end-page.start?'#101114':
        i%4?(black?'#14181d':'#1c2026'):(black?'#232830':'#282f36'))
    }
  }
  g.save()
  g.beginPath()
  g.rect(left,22,w-left,h-22)
  g.clip()
  const scale=(w-left)/page.span
  for(const e of events) {
    const len=(e.end-e.start)*scale,x=left+e.start*scale
    const y=22+rh*(e.key<0?7:top-e.key)
    fill(x+.5,y+1,Math.max(1,len-1),rh-2,color)
    if(len>=28) label(pitch(e.key),x+len/2,y+rh/2,'#162124')
  }
  g.restore()
  canvas.parentElement.style.setProperty('--keys',left+'px')
}

export function createStudio() {
  const root=document.createElement('section')
  root.className='chip-studio'
  root.hidden=true
  root.innerHTML=`
    <div class="studio-rack"></div>
    <div class="studio-legend"><strong></strong><span></span>
      <select aria-label="Studio grid duration per step">
        <option value="44100">62.5 ms/step</option>
        <option value="88200" selected>125 ms/step</option>
        <option value="176400">250 ms/step</option>
      </select>
    </div>
    <div class="studio-roll"><canvas role="img"></canvas><div class="studio-line"></div></div>`
  const rack=root.firstElementChild,select=root.querySelector('select')
  const info=root.querySelector('strong'),count=root.querySelector('.studio-legend span')
  const grid=root.querySelector('canvas')
  let chosen,signature,rendered,gridKey,top,entries=[],data,autoPick=true
  const span=()=>Number(select.value)
  function reset() {
    data=rendered=signature=chosen=top=gridKey=null
    autoPick=true
  }
  function build(rows,paint) {
    const old=rack.scrollTop
    rack.replaceChildren()
    entries=rows.map(({p,row},i)=>{
      const {lane,label}=row
      const line=document.createElement('div'),color=colors[i%colors.length]
      line.className='studio-channel'
      line.style.setProperty('--voice',color)
      const b=document.createElement('button')
      b.type='button'
      b.setAttribute('aria-label','Inspect '+p.d.title+' '+label)
      b.innerHTML='<strong></strong><small></small><span></span>'
      b.firstChild.textContent=label
      b.children[1].textContent=p.d.title
      b.onclick=()=>{autoPick=false;chosen=lane;paint()}
      line.append(b,p.buttons.get(lane))
      rack.append(line)
      return {lane,label,b,color,line,strip:b.lastChild,title:p.d.title}
    })
    rack.scrollTop=old
    rendered=gridKey=null
  }
  function bars(entry,events,stripWidth) {
    const strip=entry.strip
    strip.replaceChildren()
    for(const e of events) {
      const bar=document.createElement('i')
      bar.style.left=100*e.start/data.span+'%'
      bar.style.width=100*(e.end-e.start)/data.span+'%'
      const name=pitch(e.key)
      bar.title=name
      if((e.end-e.start)*stripWidth/data.span>27) bar.textContent=name
      strip.append(bar)
    }
  }
  function draw(rows,at,mix,paint) {
    if(!rows.length) return
    const key=rows.map(({p,row})=>p.d.title+row.lane+row.label).join('|')
    if(key!==signature || !rack.contains(rows[0].p.buttons.get(rows[0].row.lane))) {
      build(rows,paint)
      signature=key
    }
    if(!data || data.span!==span()) data={start:0,span:span(),end:span(),lanes:[]}
    const t=Math.min(data.span,Math.max(0,at-data.start))
    const pos=Math.min(16,Math.floor(16*t/data.span)+1)
    let active=entries.find(e=>e.lane===chosen)
    if(!active || autoPick) {
      const sounding=entries.find(e=>data.lanes[e.lane]?.length)
      active=sounding||active||entries[0]
      chosen=active.lane
      if(sounding) autoPick=false
    }
    const width=grid.clientWidth,height=grid.clientHeight
    const changed=rendered!==data || rendered.width!==width
    if(changed) {
      rendered=data
      rendered.width=width
      const stripWidth=entries[0].strip.clientWidth
      for(const entry of entries) bars(entry,data.lanes[entry.lane]||[],stripWidth)
      gridKey=null
    }
    const events=data.lanes[chosen]||[]
    top=topKey(events,t,top)
    const nextKey=[width,height,chosen,top].join('/')
    if(nextKey!==gridKey) {
      gridKey=nextKey
      drawGrid(grid,data,events,top,active.color)
      grid.setAttribute('aria-label',active.title+' '+active.label+' piano roll · 16 steps')
      for(const entry of entries) entry.b.setAttribute('aria-pressed',String(chosen===entry.lane))
      info.style.color=active.color
    }
    for(const {lane,line} of entries) {
      const quiet=mix.solo>=0?lane!==mix.solo:mix.muted.has(lane)
      if(quiet!==line.classList.contains('quiet')) line.classList.toggle('quiet',quiet)
    }
    const note=events.find(e=>e.start<=t && e.end>t)
    const title=active.label+(note?' · '+pitch(note.key):'')
    const step='Step '+(data.start*16/data.span+pos)
    if(info.textContent!==title) info.textContent=title
    if(count.textContent!==step) count.textContent=step
    root.style.setProperty('--play',(t/data.span*100).toFixed(3)+'%')
    root.classList.toggle('running',at>=0 && !!data.lanes.length)
  }
  return {root,select,span,reset,draw,page(value){data=value}}
}
