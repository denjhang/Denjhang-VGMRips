// SPDX-License-Identifier: GPL-3.0-only
// Read-only VGM Studio arrangement and piano roll.
import {channelReadout,noteNames} from './dmg-panel.js?v=studio-2'
import {channelQuiet} from './chip-view.js?v=solo-1'

import {colors,clamp,ruler,zoomStart,stamp,pitchWindow,viewEvents,scoreIndex,drawMap} from './studio-map.js?v=studio-2'
import {drawRoll,keyWidth,rulerHeight} from './studio-roll.js?v=studio-2'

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

const stepCounts=[32,24,16,12,8,6,4,3,2]
const rowSizes=[30,36,44,54,68,86,110,136,160]
const keySizes=[7,9,12,15,19,24,30,38,48]
const settingsKey='vgm.studio.layout.2'

function tools(name,axis) {
  const type=axis==='x'?'time':name==='Arrangement'?'track height':'pitch height'
  const label=name+' '+type
  return `<div class="st-zoom"><span aria-hidden="true">${axis==='x'?'↔':'↕'}</span>
    <button type="button" aria-label="${label} zoom out" title="${label} zoom out" data-zoom="${axis}-">−</button>
    <button type="button" aria-label="${label} zoom in" title="${label} zoom in" data-zoom="${axis}+">+</button></div>`
}

function pane(name,isMap) {
  const prefix=isMap?'map':'roll'
  return `<section class="st-pane st-${prefix}">
    <div class="st-tools">
      <strong>${name}</strong><small></small>
      <div class="st-buttons">
        <button type="button" class="st-follow" aria-label="${name} follow playhead" title="Follow playhead">Follow</button>
        ${tools(name,'x')}${tools(name,'y')}
      </div>
    </div>
    <div class="st-view">
      ${isMap?'<div class="st-tracks"><div class="st-label"><span>Track / Patch</span>Mix</div><div class="st-scroll"></div></div>':''}
      <div class="st-chart">
        <canvas role="img" tabindex="0" aria-label="${name}" title="Drag to pan · Ctrl + wheel to zoom time · Alt + wheel to zoom height"></canvas>
        ${isMap?'<div class="st-region"></div>':''}
        <div class="st-head"></div>
      </div>
      <input class="st-rail st-y" type="range" min="0" max="0" value="0" step="any" aria-label="Scroll ${isMap?'tracks':'pitches'} vertically">
      <input class="st-rail st-x" type="range" min="0" max="0" value="0" step="any" aria-label="Scroll ${name} horizontally">
    </div>
  </section>`
}

function controls(root) {
  const get=s=>root.querySelector(s)
  return {root,canvas:get('canvas'),x:get('.st-x'),y:get('.st-y'),follow:get('.st-follow'),
    head:get('.st-head'),info:get('small'),left:0,span:1,manual:null,scroll:0,zoom:0,vertical:1}
}

function rail(el,value,extent,total) {
  const max=Math.max(0,total-extent)
  if(Number(el.max)!==max) el.max=String(max)
  if(el.disabled!==!max) el.disabled=!max
  if(Math.abs(+el.value-value)>.01) el.value=String(value)
  el.style.setProperty('--thumb-size',Math.min(100,100*extent/(total||1)).toFixed(3)+'%')
}
const pressed=(el,on)=>{
  if(el.getAttribute('aria-pressed')!==String(on)) el.setAttribute('aria-pressed',String(on))
}
const setText=(el,s)=>{if(el.textContent!==s) el.textContent=s}

// Some browsers deliver movement without granting pointer capture. Keep
// listening across the document until this pointer is released or cancelled.
function drag(e,move,up) {
  const target=e.currentTarget,id=e.pointerId
  const handlers=new AbortController(),opts={signal:handlers.signal,capture:true}
  const finish=event=>{
    if(event.pointerId!=null && event.pointerId!==id) return
    handlers.abort()
    if(target.hasPointerCapture(id)) target.releasePointerCapture(id)
    if(event.type==='pointerup') up?.(event)
  }
  document.addEventListener('pointermove',v=>{if(v.pointerId===id) move(v)},opts)
  for(const type of ['pointerup','pointercancel']) document.addEventListener(type,finish,opts)
  window.addEventListener('blur',finish,opts)
  try {target.setPointerCapture(id)} catch {}
}

function patchName({p,row}) {
  const r=row.r,s=r.detail||''
  const patch=s.match(/^(I\d+|W\d+|PCM\d+|ADPCM)\b/)?.[1] || r.params?.[0]?.match(/^ALG \d/)?.[0]
  return p.d.title+(patch?' · '+patch:'')
}

export function createStudio(redraw,requestView,seek) {
  const root=document.createElement('section')
  root.className='chip-studio'
  root.hidden=true
  root.innerHTML=`
    <div class="st-bar">
      <button class="st-toggle" type="button" aria-label="Piano Roll" aria-expanded="false">Piano Roll</button>
      <button class="st-auto" type="button" title="Detect tempo and align the beat grid" aria-label="Auto BPM">Auto</button>
      <label><input type="number" min="40" max="300" step="0.1" inputmode="decimal" aria-label="Beats per minute" placeholder="—"> BPM</label>
      <select aria-label="Studio grid duration per step" title="Grid spacing">
        <option value="0">1/16</option><option value="44100">62.5 ms</option>
        <option value="88200">125 ms</option><option value="176400">250 ms</option>
      </select>
      <button type="button" class="st-reset" title="Reset views" aria-label="Reset Studio views">↺</button>
    </div>
    <div class="st-body">
      ${pane('Arrangement',true)}
      <div class="st-split" tabindex="0" role="separator" aria-orientation="horizontal" aria-label="Resize Arrangement and Piano Roll" title="Drag to resize · Double-click to reset"></div>
      ${pane('Piano Roll',false)}
    </div>`
  const $=s=>root.querySelector(s)
  const map=controls($('.st-map')),roll=controls($('.st-roll'))
  const body=$('.st-body'),divider=$('.st-split'),list=$('.st-scroll'),region=$('.st-region')
  const toggle=$('.st-toggle'),auto=$('.st-auto'),bpm=$('.st-bar input'),select=$('.st-bar select')
  let score,decoder,abort,track,total,loop,tempo,error,manualBpm,split,data,top,manualPitch
  let entries=[],signature,chosen,at=0,autoPick=true,now=0,job,needsView=false
  const expanded=()=>!roll.root.hidden
  const step=()=>+select.value/16 || 44100*15/(manualBpm||tempo?.bpm||120)
  const origin=()=>manualBpm || +select.value ? 0 : tempo?.origin||0
  const span=()=>expanded()?clamp(Math.round(stepCounts[roll.zoom]*step()),4410,529200):0
  function refresh(view=false) {
    needsView||=view
    if(job) return
    job=requestAnimationFrame(()=>{
      job=0
      redraw()
      if(needsView && expanded() && !root.hidden) requestView()
      needsView=false
    })
  }
  function settings(s={}) {
    const idx=(v,max,d)=>Number.isInteger(v)?clamp(v,0,max):d
    split=clamp(Number(s.split)||.45,.12,.88)
    map.zoom=0
    map.vertical=idx(s.my,rowSizes.length-1,1)
    roll.zoom=idx(s.rx,stepCounts.length-1,2)
    roll.vertical=idx(s.ry,keySizes.length-1,3)
  }
  function save() {
    try {localStorage.setItem(settingsKey,JSON.stringify({split,my:map.vertical,rx:roll.zoom,ry:roll.vertical}))} catch {}
  }
  try {settings(JSON.parse(localStorage.getItem(settingsKey))||{})} catch {settings()}
  function expand(value) {
    divider.hidden=roll.root.hidden=!value
    toggle.setAttribute('aria-expanded',String(value))
    root.classList.toggle('st-dual',value)
    if(!value) data=null
  }
  expand(false)
  toggle.onclick=()=>{expand(!expanded());redraw();requestView()}
  function stopIndex() {
    abort?.abort()
    decoder?.terminate()
    abort=decoder=null
  }
  function reset(next) {
    data=null
    if(track===next) return
    stopIndex()
    track=next
    total=Math.max(1,track.samples+track.loop)
    loop=track.loop?track.samples-track.loop:0
    score=scoreIndex()
    tempo=error=manualBpm=signature=chosen=top=manualPitch=null
    map.manual=roll.manual=null
    map.zoom=map.left=0
    map.scroll=0
    autoPick=true
    select.value='0'
    bpm.value=''
  }
  async function index(read) {
    if(abort || !track || score.until>=total || error || !read) return
    const id=abort=new AbortController()
    function fail() {
      if(id!==abort) return
      stopIndex()
      error='Score unavailable'
      refresh()
    }
    try {
      const bytes=await read(id.signal)
      if(id!==abort) return
      decoder=new Worker(new URL('./studio-score.js?v=studio-2',import.meta.url),{type:'module'})
      decoder.onerror=fail
      decoder.onmessage=({data:page})=>{
        if(id!==abort) return
        if(page.error) return fail()
        total=page.total
        score.append(page)
        const detected='tempo' in page && !manualBpm && !+select.value
        if('tempo' in page) tempo=page.tempo
        if(page.end>=total) stopIndex()
        refresh(!!detected)
      }
      decoder.postMessage(bytes)
    } catch {fail()}
  }
  function displayTempo() {
    const automatic=!manualBpm && !+select.value
    pressed(auto,automatic)
    if(document.activeElement!==bpm) {
      const value=+select.value?44100*15/step():manualBpm||tempo?.bpm
      const shown=value?String(+value.toFixed(1)):''
      if(bpm.value!==shown) bpm.value=shown
    }
    auto.title=automatic?(tempo?'Beat grid aligned · '+Math.round(tempo.confidence*100)+'% confidence':
      score.until===total?'No clear beat · using 125 ms steps':'Listening for a steady beat'):'Restore automatic beat alignment'
  }
  select.onchange=()=>{manualBpm=null;refresh(true)}
  auto.onclick=()=>{manualBpm=null;select.value='0';refresh(true)}
  bpm.oninput=()=>{
    if(+bpm.value>=40 && +bpm.value<=300) {
      manualBpm=+bpm.value
      select.value='0'
      refresh(true)
    }
  }
  bpm.onchange=()=>{
    manualBpm=bpm.value?clamp(+bpm.value,40,300):null
    select.value='0'
    bpm.value=manualBpm||''
    refresh(true)
  }
  bpm.onkeydown=e=>{if(e.key==='Enter') bpm.blur()}

  function setSplit(px,persist) {
    const height=body.clientHeight-divider.offsetHeight
    if(height<=0) return
    const size=clamp(px,Math.min(height*.4,118),height-Math.min(height*.4,152))
    if(persist) split=size/height
    body.style.setProperty('--split',Math.round(size)+'px')
    divider.setAttribute('aria-valuenow',String(Math.round(size/height*100)))
  }
  function resize(px) {setSplit(px,true);refresh()}
  divider.onpointerdown=e=>{
    if(e.button!==0) return
    const y=e.clientY,h=map.root.offsetHeight
    drag(e,v=>resize(h+v.clientY-y),save)
  }
  divider.ondblclick=()=>{split=.45;save();refresh()}
  divider.onkeydown=e=>{
    if(e.key==='Home') divider.ondblclick()
    else if(e.key==='ArrowUp'||e.key==='ArrowDown') {
      resize(map.root.offsetHeight+(e.key==='ArrowUp'?-1:1)*(e.shiftKey?32:8))
      save()
    } else return
    e.preventDefault()
  }
  $('.st-reset').onclick=()=>{
    settings()
    map.manual=roll.manual=manualPitch=null
    map.scroll=0
    save()
    refresh(true)
  }
  function maxZoom(v) {
    return v===map?Math.max(0,Math.ceil(Math.log2(Math.max(1,total/4410))/Math.log2(4/3))):stepCounts.length-1
  }
  function timeSpan(v) {
    return v===map?Math.min(total,Math.max(4410,Math.round(total*.75**v.zoom))):span()
  }
  function pan(v,x,y) {
    if(x!=null) v.manual=Math.round(clamp(x,0,total-v.span))
    if(y!=null) {
      if(v===map) v.scroll=clamp(y,0,map.max)
      else manualPitch=pitchWindow(96-y,roll.rows)
    }
    refresh(v===roll && x!=null)
  }
  function zoom(v,axis,delta,anchor) {
    const isMap=v===map
    if(axis==='x') {
      v.zoom=clamp(v.zoom+delta,0,maxZoom(v))
      const next=timeSpan(v)
      const center=anchor??(!isMap && at>=v.left && at<v.left+v.span?now:v.left+v.span/2)
      if(v.manual!=null || anchor!=null)
        v.manual=zoomStart(v.left,v.span,next,total,center)
      else if(isMap) v.left=zoomStart(v.left,v.span,next,total,now)
    } else {
      const sizes=isMap?rowSizes:keySizes
      const index=clamp(v.vertical+delta,0,sizes.length-1)
      if(isMap) v.scroll=v.scroll*sizes[index]/sizes[v.vertical]
      else if(manualPitch!=null) {
        const rows=(v.canvas.clientHeight-rulerHeight)/sizes[index]
        manualPitch=pitchWindow(manualPitch+(rows-roll.rows)/2,rows)
      }
      v.vertical=index
    }
    save()
    refresh(v===roll && axis==='x')
  }
  function selectLane(lane) {
    chosen=lane
    top=manualPitch=null
    autoPick=false
    refresh()
  }
  function gestures(v) {
    const isMap=v===map,c=v.canvas
    const left=()=>isMap?0:keyWidth(c.clientWidth)
    const time=x=>Math.round(clamp(v.left+v.span*(x-left())/(c.clientWidth-left()),0,total))
    const scroll=()=>isMap?map.scroll:96-top
    const moveY=dy=>isMap?dy:dy/keySizes[v.vertical]
    const moveX=dx=>dx*v.span/(c.clientWidth-left())
    v.follow.onclick=()=>{
      if(v.manual!=null || !isMap && manualPitch!=null) {
        v.manual=null
        if(!isMap) manualPitch=top=null
        refresh(!isMap)
      } else pan(v,v.left,scroll())
    }
    v.x.oninput=()=>pan(v,+v.x.value)
    v.y.oninput=()=>pan(v,null,+v.y.value)
    for(const button of v.root.querySelectorAll('[data-zoom]')) {
      const [axis,sign]=button.dataset.zoom
      button.onclick=()=>zoom(v,axis,sign==='+'?1:-1)
    }
    c.onpointerdown=e=>{
      if(e.button!==0 || !e.isPrimary) return
      const x=e.clientX,y=e.clientY,sx=v.left,sy=scroll()
      const point=time(e.offsetX),head=e.offsetY<(isMap?ruler:rulerHeight)
      const trackIndex=Math.floor((e.offsetY-ruler+sy)/map.row)
      let moved=false
      drag(e,m=>{
        const dx=x-m.clientX,dy=y-m.clientY
        if(!moved && Math.hypot(dx,dy)<4) return
        moved=true
        pan(v,Math.abs(dx)>2 && v.span<total?sx+moveX(dx):null,Math.abs(dy)>2?sy+moveY(dy):null)
      },()=>{
        if(moved) return
        if(head) seek(point)
        else if(isMap) {
          if(entries[trackIndex]) selectLane(entries[trackIndex].lane)
          if(expanded()) pan(roll,point-roll.span/2)
        }
      })
    }
    function wheel(e) {
      e.preventDefault()
      const scale=e.deltaMode===1?16:e.deltaMode===2?c.clientHeight:1
      if(e.ctrlKey || e.metaKey || e.altKey) {
        zoom(v,e.altKey?'y':'x',e.deltaY<0?1:-1,time(e.clientX-c.getBoundingClientRect().left))
        return
      }
      const dx=(e.deltaX || (e.shiftKey?e.deltaY:0))*scale
      const dy=e.shiftKey?0:e.deltaY*scale
      pan(v,dx?v.left+moveX(dx):null,dy?scroll()+moveY(dy):null)
    }
    c.addEventListener('wheel',wheel,{passive:false})
    c.onkeydown=e=>{
      if(e.key==='ArrowLeft'||e.key==='ArrowRight') pan(v,v.left+(e.key==='ArrowRight'?1:-1)*v.span/8)
      else if(e.key==='ArrowUp'||e.key==='ArrowDown') pan(v,null,scroll()+(e.key==='ArrowUp'?-1:1)*(isMap?map.row:1))
      else if(e.key==='Home'||e.key==='End') pan(v,e.key==='Home'?0:total)
      else return
      e.preventDefault()
    }
  }
  gestures(map)
  gestures(roll)
  function build(rows) {
    list.replaceChildren()
    entries=rows.map(({p,row},i)=>{
      const {lane,label}=row,color=colors[i%colors.length]
      const line=document.createElement('div')
      line.className='st-channel'
      line.style.setProperty('--voice',color)
      const b=document.createElement('button')
      b.type='button'
      b.setAttribute('aria-label','Inspect '+p.d.title+' '+label)
      b.innerHTML='<b></b><span></span>'
      b.firstChild.textContent=label
      b.onclick=()=>selectLane(lane)
      line.append(b,p.buttons.get(lane))
      list.append(line)
      return {lane,label,b,color,line,title:p.d.title}
    })
    map.key=roll.key=null
  }
  function view(v) {
    const isMap=v===map
    v.zoom=Math.min(v.zoom,maxZoom(v))
    v.span=timeSpan(v)
    if(v.manual!=null) v.left=clamp(v.manual,0,total-v.span)
    else if(!isMap) v.left=Math.floor(Math.min(now,total-1)/v.span)*v.span
    else if(now<v.left || now>v.left+.8*v.span) v.left=now-.125*v.span
    if(isMap) v.left=Math.round(clamp(v.left,0,total-v.span))
    const x=(now-v.left)/v.span
    v.head.hidden=at<0 || x<0 || x>1
    const keys=isMap?0:keyWidth(v.canvas.clientWidth)
    if(!v.head.hidden) v.head.style.left=(keys+x*(v.canvas.clientWidth-keys)).toFixed(2)+'px'
    pressed(v.follow,v.manual==null && (isMap||manualPitch==null))
    rail(v.x,v.left,v.span,total)
    for(const b of v.root.querySelectorAll('[data-zoom]')) {
      const [axis,sign]=b.dataset.zoom
      const n=axis==='x'?v.zoom:v.vertical
      const limit=axis==='x'?maxZoom(v):(isMap?rowSizes:keySizes).length-1
      const disabled=sign==='+'?n>=limit:n===0
      if(disabled!==b.disabled) b.disabled=disabled
    }
  }
  list.onscroll=()=>{
    if(Math.abs(list.scrollTop-map.scroll)>1) { map.scroll=list.scrollTop;refresh() }
  }
  function draw(rows,sample,mix) {
    if(!rows.length || !track || !body.clientWidth) return
    at=sample
    now=Math.max(0,at)
    const key=rows.map(({p,row})=>p.d.title+row.lane+row.label).join('|')
    if(key!==signature || !list.contains(rows[0].p.buttons.get(rows[0].row.lane))) {
      build(rows)
      signature=key
    }
    if(expanded()) setSplit((body.clientHeight-divider.offsetHeight)*split,false)
    displayTempo()
    view(map)
    const w=map.canvas.clientWidth,h=map.canvas.clientHeight
    const fit=Math.max(36,(h-ruler)/entries.length)
    map.row=clamp(fit*rowSizes[map.vertical]/36,30,210)
    map.max=Math.max(0,Math.round(map.row*entries.length)-(h-ruler))
    map.scroll=Math.round(clamp(map.scroll,0,map.max))
    if(map.row!==map.lastRow) {
      map.lastRow=map.row
      list.style.setProperty('--row',map.row+'px')
    }
    if(Math.abs(list.scrollTop-map.scroll)>.5) list.scrollTop=map.scroll
    rail(map.y,map.scroll,h-ruler,entries.length*map.row)
    const activeNow=entries.find(e=>data?.lanes[e.lane]?.length || score.lanes[e.lane]?.chunks.length)
    let active=entries.find(e=>e.lane===chosen)
    if(!active || autoPick) {
      active=activeNow||active||entries[0]
      chosen=active.lane
      if(activeNow) autoPick=false
    }
    for(const [i,entry] of entries.entries()) {
      const {lane,line,b}=entry
      const quiet=channelQuiet(mix,lane)
      if(quiet!==entry.quiet) {entry.quiet=quiet;line.classList.toggle('quiet',quiet);map.key=null}
      pressed(b,chosen===lane)
      const name=patchName(rows[i])
      if(b.lastChild.textContent!==name) b.lastChild.textContent=b.lastChild.title=name
    }
    const keyMap=[map.left,map.span,map.scroll,w,h,chosen,map.row,score.until,step(),origin()].join('/')
    if(keyMap!==map.key) {
      map.key=keyMap
      drawMap(map.canvas,{score,entries,chosen,from:map.left,span:map.span,scroll:map.scroll,row:map.row,loop,step:step(),origin:origin()})
    }
    const progress=score.until<total?' · '+Math.floor(score.until*100/total)+'%':''
    setText(map.info,error||stamp(map.left)+'–'+stamp(Math.min(total,map.left+map.span))+progress)
    region.hidden=!expanded()
    if(!expanded()) return
    view(roll)
    region.style.left=(roll.left-map.left)/map.span*100+'%'
    region.style.width=roll.span/map.span*100+'%'
    const cw=roll.canvas.clientWidth,ch=roll.canvas.clientHeight
    const rowHeight=keySizes[roll.vertical]
    roll.rows=Math.max(1,(ch-rulerHeight)/rowHeight)
    const lane=active.lane
    const end=Math.min(total,roll.left+roll.span)
    const cached=data && data.start<=roll.left && data.end>=end
    const events=cached?viewEvents(data,lane,roll.left,roll.span):[]
    if(!cached) score.each(lane,roll.left,end,(start,end,key)=>events.push({start,end,key}))
    if(manualPitch==null) {
      const focus=events.find(e=>e.start<=now && now<e.end)||events[0]
      const pitch=focus?.key===-1?36:focus?.key
      if(pitch!=null && (top==null || pitch>top || pitch<top-roll.rows+1))
        top=pitch+Math.floor(roll.rows/2)
    }
    top=pitchWindow(manualPitch??top??43,roll.rows)
    rail(roll.y,96-top,roll.rows,97)
    setText(roll.info,active.label+' · '+stamp(roll.left,true))
    roll.info.style.color=active.color
    const keyRoll=[cw,ch,lane,top,roll.left,roll.span,step(),origin(),rowHeight,events.length,cached?data.start:score.until].join('/')
    if(keyRoll!==roll.key) {
      roll.key=keyRoll
      roll.canvas.setAttribute('aria-label',active.title+' '+active.label+' piano roll')
      roll.head.parentElement.style.setProperty('--keyboard',keyWidth(cw)+'px')
      drawRoll(roll.canvas,{events,start:roll.left,span:roll.span,total,step:step(),origin:origin(),top,rowHeight,color:active.color})
    }
  }
  function usesSplit(d,frame) {
    return Array.isArray(frame) && frame.some((r,i)=>/^EX[234]$/.test(r.label) && score?.lanes[d.base+i]?.chunks.length)
  }
  return {root,index,span,reset,draw,usesSplit,page(value){data=value},viewStart:()=>roll.manual,
    dispose(){cancelAnimationFrame(job);stopIndex()}}
}
