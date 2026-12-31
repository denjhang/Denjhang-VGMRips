// SPDX-License-Identifier: GPL-3.0-only
import {artworkSheets,dmgRenderer} from './dmg-panel.js?v=7'
import {voiceRenderer} from './chip-display.js?v=3'
import {idleLayout,scopeStep,scopeWidth} from './chip-layout.js'
import {idleFrames} from './chip-state.js'

function element(tag,cls,text) {
  const el=document.createElement(tag)
  if(cls) el.className=cls
  if(text) el.textContent=text
  return el
}

// The OPL4 web recordings contain one pass. Map the second pass back to
// the same source positions, just as the recording transport does.
export async function recordingScopes(track,signal) {
  const response=await fetch('./rendered/'+track.sha256+'.scope.gz',{signal,mode:'same-origin',redirect:'error'})
  if(!response.ok) throw Error('Recording traces unavailable')
  const compressed=new Uint8Array(await response.arrayBuffer())
  const packed=compressed[0]===31 && compressed[1]===139 ? new Uint8Array(await new Response(
    new Blob([compressed]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()) : compressed
  const wave=new Int8Array(47*scopeWidth)
  const step=scopeStep*2
  if(packed.length!==Math.ceil(track.samples/step)*wave.length/2) throw Error('Invalid recording traces')
  return sample=>{
    const time=sample>=track.samples ? sample-track.loop : sample
    const pos=Math.floor(Math.min(time,track.samples-1)/step)*wave.length/2
    for(let i=0;i<wave.length;i+=2) {
      const v=packed[pos+i/2]
      wave[i]=v<<4
      wave[i+1]=v&240
    }
    return wave
  }
}

function registerRows(list,rows) {
  if(!list.childElementCount) for(const r of rows) {
    const line=element('div')
    line.append(element('strong'),element('pre'))
    list.append(line)
  }
  for(let i=0;i<rows.length;i++) {
    const row=rows[i],line=list.children[i]
    const pan=row.panType==='steps' ? '  PAN '+row.panLeft+'/'+row.panRight+
      (row.rearPanLeft!=null ? '  REAR '+row.rearPanLeft+'/'+row.rearPanRight : '') : ''
    const text=[row.detail+pan,...row.params].join('\n')
    if(line.firstChild.textContent!==row.label) line.firstChild.textContent=row.label
    if(line.lastChild.textContent!==text) line.lastChild.textContent=text
  }
}

export function createChipPanel(bar,open,remember,initial) {
  const panel=element('section','dmg-panel')
  panel.innerHTML=`
    <div class="dmg-head">
      <button type="button" class="dmg-toggle" aria-controls="dmg-screen">
        <span class="dmg-chevron" aria-hidden="true"></span><span class="chip-title"></span>
        <small class="dmg-status"></small>
      </button>
      <button type="button" class="dmg-zoom">
        <svg aria-hidden="true" viewBox="0 0 20 20"><path d="M3 8V3H8 M12 3H17V8 M3 12V17H8 M17 12V17H12"/></svg>
      </button>
    </div>
    <div id="dmg-screen">
      <div class="chip-tools"><div class="chip-tabs"></div>
        <button type="button" class="chip-reg" aria-pressed="false">Registers</button>
      </div>
      <div class="chip-views"></div>
      <div class="dmg-caption"><span></span><a href="./mdplayer/NOTICE.txt" target="_blank" rel="noopener">MDPlayer</a></div>
    </div>`
  const $=sel=>panel.querySelector(sel)
  const screen=$('#dmg-screen'),views=$('.chip-views'),tabs=$('.chip-tabs')
  const toggle=$('.dmg-toggle'),zoom=$('.dmg-zoom'),status=$('.dmg-status'),reg=$('.chip-reg')
  const dialog=element('dialog','dmg-dialog')
  dialog.setAttribute('aria-label','Chip player')
  const marker=document.createComment('player')
  let track=initial,audio=null,source=null,worker=null,epoch=0,frame=0,previous=-1
  let layout,panes=[],loaded=null,busy=false,requested=false,disposed=false,failed=false
  let selected=-1,details=false,lastFrames,at=-1,controller=null,recording=null

  function visible() { return !disposed && open && !document.hidden && !failed }
  function labels() {
    status.textContent=failed?'Unavailable':!audio?'Ready':audio.paused?'Paused':'Live'
    status.classList.toggle('is-live',!failed && !!audio && !audio.paused)
  }
  function fail(id) {
    if(id!==epoch || disposed) return
    failed=true
    labels()
    worker?.terminate()
    worker=null
  }
  function paint() {
    if(!visible() || !loaded || !lastFrames) return
    const waves=at<0 ? null : recording?.(at) ?? audio?.scopeAt?.(at)
    const narrow=views.clientWidth<525
    for(const [i,p] of panes.entries()) {
      if(p.wrap.hidden) continue
      const rows=lastFrames[i]
      if(details && !p.dmg) {
        registerRows(p.list,rows)
        continue
      }
      const width=narrow?336:p.dmg?372:448
      const displayScale=p.canvas.getBoundingClientRect().width/width
      if(!displayScale) continue
      const scale=Math.max(1,Math.min(narrow?3:4,Math.floor(displayScale*window.devicePixelRatio)))
      p.paint(rows,narrow,at,scale,waves,p.d.base,displayScale)
    }
  }
  function choose(index) {
    selected=index
    for(const [i,p] of panes.entries()) {
      p.wrap.hidden=selected>=0 && selected!==i
      p.list.hidden=!details || p.dmg
      p.canvas.hidden=details && !p.dmg
    }
    reg.hidden=panes.every(p=>p.dmg || p.wrap.hidden)
    for(const [i,b] of Array.from(tabs.querySelectorAll('button')).entries())
      b.setAttribute('aria-pressed',String(selected===i-1))
    reg.setAttribute('aria-pressed',String(details))
    reg.textContent=details?'Keyboards':'Registers'
    views.scrollTop=0
    paint()
  }
  reg.onclick=()=>{details=!details;choose(selected)}

  function setup() {
    const next=idleLayout(track.chips)
    const same=layout && next.length===layout.length && next.every((d,i)=>d.title===layout[i].title)
    layout=next
    lastFrames=idleFrames(layout)
    if(same) { paint();return }
    panes=[]
    tabs.replaceChildren()
    views.replaceChildren()
    details=false
    const solo=layout.length===1
    const dmgOnly=solo && layout[0].type===19
    $('.chip-title').textContent=solo?layout[0].title+' Keyboard':'Chip keyboards'
    $('.chip-tools').hidden=dmgOnly
    $('.dmg-caption span').textContent=dmgOnly?'NOISE keys follow the NR43 clock':
      layout[0]?.type===39?'F / R · Front and rear stereo pairs':
      'PAN · Routing     VOL · Level     SCOPE · Voice'
    panel.classList.toggle('single-dmg',dmgOnly)
    if(!solo) for(const [i,title] of ['All',...layout.map(d=>d.title)].entries()) {
      const b=element('button',null,title)
      b.type='button'
      b.onclick=()=>choose(i-1)
      tabs.append(b)
    }
    for(const d of layout) {
      const dmg=d.type===19
      const wrap=element('section','chip-unit')
      const canvas=element('canvas')
      canvas.setAttribute('role','img')
      canvas.setAttribute('aria-label',d.title+' channel keyboards, pan, levels and oscilloscopes')
      const list=element('div','chip-registers')
      if(!solo) wrap.append(element('h3',null,d.title))
      else if(!dmg) tabs.append(element('span',null,d.count+(d.count===1?' channel':' channels')))
      wrap.append(canvas,list)
      views.append(wrap)
      panes.push({d,dmg,wrap,canvas,list,paint:(dmg?dmgRenderer:voiceRenderer)(canvas,loaded,d)})
    }
    choose(-1)
  }

  function request() {
    frame=0
    if(!visible() || !audio || !worker) return
    const sample=Math.max(0,Math.floor(audio.currentTime*44100))
    if(!busy && sample!==previous) {
      previous=sample
      busy=true
      worker.postMessage({sample})
    }
    if(!audio.paused) frame=requestAnimationFrame(request)
  }
  async function start() {
    const id=epoch
    requested=true
    try {
      loaded=await artworkSheets()
      if(id!==epoch || disposed) return
      setup()
      if(!audio || !source) return
      const data=typeof source==='function' ? await source() : source
      if(id!==epoch || disposed) return
      if(track.rendered) {
        controller=new AbortController()
        recordingScopes(track,controller.signal).then(fn=>{
          if(id===epoch && !disposed) { recording=fn;paint() }
        }).catch(()=>{ if(id===epoch && !disposed) $('.dmg-caption span').textContent='Recording traces unavailable' })
      }
      worker=new Worker(new URL('./chip-worker.js',import.meta.url),{type:'module'})
      worker.onerror=()=>fail(id)
      worker.onmessage=({data})=>{
        if(id!==epoch || disposed) return
        if(data.error) return fail(id)
        busy=false
        lastFrames=data.frames
        at=data.sample
        if(Math.abs(at-audio.currentTime*44100)<11025 || audio.paused) paint()
        if(!frame && previous!==Math.floor(audio.currentTime*44100)) request()
      }
      previous=Math.floor(audio.currentTime*44100)
      busy=true
      worker.postMessage({bytes:data,sample:previous})
      if(!frame && !audio.paused) frame=requestAnimationFrame(request)
    } catch { fail(id) }
  }
  function update() {
    cancelAnimationFrame(frame)
    frame=0
    if(disposed) return
    labels()
    if(!visible()) return
    if(!requested) start()
    else request()
  }
  function setOpen(value) {
    open=value
    screen.hidden=!open
    toggle.setAttribute('aria-expanded',String(open))
    zoom.hidden=!open
    update()
    if(open) paint()
  }
  function zoomLabel() {
    zoom.title=dialog.open?'Exit enlarged view':'Enlarge keyboard'
    zoom.setAttribute('aria-label',zoom.title)
    zoom.querySelector('path').setAttribute('d',dialog.open?
      'M3 8H8V3 M12 3V8H17 M3 12H8V17 M12 17V12H17':'M3 8V3H8 M12 3H17V8 M3 12V17H8 M17 12V17H12')
  }
  function shrink() {
    if(dialog.open) dialog.close()
    if(marker.parentNode) marker.replaceWith(bar)
    dialog.remove()
    zoomLabel()
  }
  zoom.onclick=()=>{
    if(dialog.open) shrink()
    else {
      bar.before(marker)
      dialog.append(bar)
      document.body.append(dialog)
      dialog.showModal()
      zoomLabel()
    }
    zoom.focus({preventScroll:true})
  }
  dialog.oncancel=e=>{e.preventDefault();shrink();zoom.focus({preventScroll:true})}
  dialog.onclick=e=>{if(e.target===dialog) shrink()}
  toggle.onclick=()=>{
    if(dialog.open) shrink()
    setOpen(!open)
    remember(open)
  }
  const resize=new ResizeObserver(()=>paint())
  function release() {
    epoch++
    if(audio) audio.onscope=null
    worker?.terminate()
    controller?.abort()
    worker=controller=recording=null
    busy=requested=failed=false
    at=previous=-1
    lastFrames=null
    cancelAnimationFrame(frame)
    frame=0
  }
  bar.append(panel)
  resize.observe(views)
  document.addEventListener('visibilitychange',update)
  zoomLabel()
  $('.chip-title').textContent=track.chips.length===1?track.chips[0]+' Keyboard':'Chip keyboards'
  setOpen(open)
  return {
    bind(player,vgm,currentTrack) {
      release()
      if(currentTrack) track=currentTrack
      audio=player
      source=vgm
      if(audio) audio.onscope=paint
      update()
      if(open && audio && !dialog.open && panel.getBoundingClientRect().bottom<48)
        bar.scrollIntoView({block:'start'})
    },
    sync:update,
    dispose() {
      disposed=true
      release()
      resize.disconnect()
      document.removeEventListener('visibilitychange',update)
      shrink()
      panel.remove()
      source=audio=null
    }
  }
}
