// SPDX-License-Identifier: GPL-3.0-only
import {artworkSheets,dmgRenderer} from './dmg-panel.js?v=scope-077032a555b2'
import {withPcmPeaks} from './chip-envelope.js?v=scope-077032a555b2'
import {voiceRenderer} from './chip-display.js?v=scope-077032a555b2'
import {channelRows,chipOrder,keyboardBox,mixer,toggleChannel,channelMask,pruneSolo} from './chip-view.js?v=keys-1'
import {registerView,scopeGrid,scopeView} from './chip-modes.js?v=scope-077032a555b2'
import {idleLayout,scopeStep,scopeWidth} from './chip-layout.js?v=keys-1'
import {createStudio} from './chip-studio.js?v=keys-1'
import {idleFrames} from './chip-state.js?v=keys-1'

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

const mixes=new WeakMap()
function mixControls(p,entry,click) {
  const group=element('div','channel-switches')
  for(const name of ['Solo','Mute']) {
    const button=element('button',name.toLowerCase())
    button.type='button'
    if(entry.inactive && name==='Solo') button.dataset.inactive='true'
    button.setAttribute('aria-label',button.title=name+' '+p.d.title+' '+entry.label)
    if(button.dataset.inactive) button.title+=' · inactive until FM3 splits'
    button.append(element('span'))
    button.onclick=()=>click(entry.lane,name==='Solo')
    group.append(button)
  }
  return group
}
function positionControls(parent,control,[x,y,w,h],width,height) {
  const style=control.style
  style.left=x*100/width+'%'
  style.top=y*100/height+'%'
  style.width=w*100/width+'%'
  style.height=h*100/height+'%'
  if(control.parentNode!==parent) parent.append(control)
}

export function createChipPanel(bar,open,remember,initial,readInitial) {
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
        <div class="chip-modes">
          <button type="button" class="chip-reg" aria-pressed="false">Registers</button>
          <button type="button" class="chip-osc" aria-pressed="false">Oscilloscope</button>
          <button type="button" class="chip-seq" aria-pressed="false">Studio</button>
        </div>
      </div>
      <div class="chip-views"></div>
      <div class="dmg-caption"><span></span><button type="button" hidden>Reset mix</button><a href="./mdplayer/NOTICE.txt" target="_blank" rel="noopener">MDPlayer</a></div>
    </div>`
  const $=sel=>panel.querySelector(sel)
  const screen=$('#dmg-screen'),views=$('.chip-views'),tabs=$('.chip-tabs')
  const toggle=$('.dmg-toggle'),zoom=$('.dmg-zoom'),status=$('.dmg-status'),reg=$('.chip-reg')
  const osc=$('.chip-osc'),reset=$('.dmg-caption button')
  const seq=$('.chip-seq')
  const studio=createStudio(paint,()=>{previous=-1;update()},sample=>{
    if(audio) audio.currentTime=sample/44100
  })
  const dialog=element('dialog','dmg-dialog')
  dialog.setAttribute('aria-label','Chip player')
  const marker=document.createComment('player')
  let track=initial,audio=null,source=null,worker=null,epoch=0,frame=0,previous=-1
  let layout,panes=[],loaded=null,busy=false,requested=false,disposed=false,failed=false
  let selected=-1,mode='keyboard',lastFrames,at=-1,controller=null,recording=null
  let mix=mixer(),idleRegisters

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
  function refreshControls(p) {
    for(const [lane,group] of p.buttons) {
      const solo=mix.solo.has(lane)
      group.firstChild.setAttribute('aria-pressed',String(solo))
      group.lastChild.setAttribute('aria-pressed',String(!solo && mix.muted.has(lane)))
      group.classList.toggle('excluded',mix.solo.size>0 && !solo)
      for(const b of group.children) b.disabled=!!track.rendered || !!b.dataset.inactive
    }
  }
  function applyMix() {
    if(audio) {
      mixes.set(audio,mix)
      audio.setChannelMask?.(...channelMask(mix))
    }
    reset.hidden=!mix.solo.size && !mix.muted.size
    for(const p of panes) refreshControls(p)
  }
  // An extended operator cannot remain solo after leaving split mode.
  // Stop the temporary solo when we can no longer follow mode changes.
  function releaseOperatorSolo() {
    if(!mix.solo.size || at<0 || !lastFrames) return
    const before=mix.solo.size
    for(const p of panes) {
      for(const lane of mix.solo) {
        const row=lastFrames[p.sourceIndex]?.[lane-p.d.base]
        if(row?.label?.startsWith('EX')) mix.solo.delete(lane)
      }
    }
    if(before!==mix.solo.size) applyMix()
  }
  function click(lane,solo) {
    if(track.rendered) return
    toggleChannel(mix,lane,solo)
    applyMix()
    paint()
  }
  reset.onclick=()=>{mix=mixer();applyMix();paint()}
  function prepareRows(p,rows) {
    const key=mode+' '+rows.map(row=>row.label+(row.inactive?'*':'')).join('|')
    if(p.rowKey===key) return
    p.rowKey=key
    for(const group of p.buttons.values()) group.remove()
    p.buttons.clear()
    p.list.replaceChildren()
    for(const row of rows) {
      p.buttons.set(row.lane,mixControls(p,row,click))
      if(mode==='registers') {
        const line=element('div','channel-surface')
        const tile=element('canvas')
        tile.setAttribute('role','img')
        line.append(tile)
        p.list.append(line)
      }
    }
    const title=p.d.title+' '+(mode==='scope'?'oscilloscopes':'keyboards')+' · '+rows.map(row=>row.label).join(', ')
    p.canvas.setAttribute('aria-label',title)
    p.plot.setAttribute('aria-label',title)
    if(panes.length===1) tabs.firstChild.textContent=rows.length+(rows.length===1?' channel':' channels')
    refreshControls(p)
  }
  function paint() {
    if(!visible() || !loaded || !lastFrames) return
    const waves=at<0 ? null : recording?.(at) ?? audio?.scopeAt?.(at)
    const eg=at<0 ? null : audio?.envelopeAt?.(at)
    const width=views.clientWidth,narrow=width<590
    if(!width) return
    const availableHeight=Math.max(170,Math.min(770,window.innerHeight*0.64))
    const frames=at<0 && mode==='registers'?idleRegisters:lastFrames
    const tracks=[]
    for(const [i,p] of panes.entries()) {
      const state=frames[p.sourceIndex]
      const rows=channelRows(p.d,state,mode==='studio' && studio.usesSplit(p.d,state))
      if(at>=0 && mix.solo.size && pruneSolo(mix,p.d,rows)) applyMix()
      if(selected>=0 && i!==selected) continue
      const before=p.rowKey
      prepareRows(p,rows)
      if(mode==='studio') {
        for(const row of rows) tracks.push({p,row})
        continue
      }
      const dirty=p.width!==width || before!==p.rowKey || p.availableHeight!==availableHeight
      p.width=width
      p.availableHeight=availableHeight
      if(mode==='registers') {
        for(const [n,row] of rows.entries()) {
          const line=p.list.children[n]
          const cell=p.register(line,row,width)
          if(line.lastBox!==cell.h || dirty) {
            positionControls(line,p.buttons.get(row.lane),cell.buttons,cell.w,cell.h)
            line.lastBox=cell.h
          }
        }
        continue
      }
      if(mode==='scope') {
        if(dirty) {
          p.grid=scopeGrid(rows.length,width,availableHeight,rows[3]?.label==='EX2')
          const {cells,width:w,height:h}=p.grid
          rows.forEach((row,n)=>{
            const {x,y}=cells[n]
            positionControls(p.surface,p.buttons.get(row.lane),[x+56,y+3,66,32],w,h)
          })
        }
        p.scopes(rows,waves,p.grid,i,mix)
        continue
      }
      const box=keyboardBox(narrow,p.dmg,rows.length)
      if(dirty) rows.forEach((row,n)=>
        positionControls(p.surface,p.buttons.get(row.lane),box.buttons(n),box.width,box.height))
      const displayScale=width/box.width
      const scale=Math.max(1,Math.min(narrow?3:4,Math.floor(displayScale*window.devicePixelRatio)))
      const visibleRows=p.d.type===15 ? withPcmPeaks(rows,audio,at) : rows
      p.paint(visibleRows,narrow,at,scale,waves,box,displayScale,eg,state)
    }
    if(mode==='studio') {
      studio.index(source && typeof source!=='function'?()=>source:readInitial)
      studio.draw(tracks,at,mix)
    }
  }
  function choose(index) {
    selected=index
    studio.root.hidden=mode!=='studio'
    for(const [i,p] of panes.entries()) {
      p.wrap.hidden=mode==='studio' || selected>=0 && selected!==i
      p.list.hidden=mode!=='registers'
      p.surface.hidden=mode==='registers'
      p.canvas.hidden=mode!=='keyboard'
      p.plot.hidden=mode!=='scope'
    }
    for(const [i,b] of Array.from(tabs.querySelectorAll('button')).entries())
      b.setAttribute('aria-pressed',String(selected===i-1))
    reg.setAttribute('aria-pressed',String(mode==='registers'))
    osc.setAttribute('aria-pressed',String(mode==='scope'))
    reg.textContent=mode==='registers'?'Keyboards':'Registers'
    osc.textContent=mode==='scope'?'Keyboards':'Oscilloscope'
    seq.setAttribute('aria-pressed',String(mode==='studio'))
    seq.textContent=mode==='studio'?'Keyboards':'Studio'
    panel.classList.toggle('studio-mode',mode==='studio')
    panel.classList.toggle('scope-mode',mode==='scope')
    const title=mode==='studio'?'Studio':mode==='scope'?'Oscilloscope':mode==='registers'?'Registers':'Keyboard'
    $('.chip-title').textContent=(panes.length===1?panes[0].d.title:'Chip')+' '+title
    $('.dmg-caption span').textContent=track.rendered?'Stereo recording · channel mix unavailable':
      'S · Solo    M · Mute'+(mode==='studio'?'    Drag to pan · Tap the ruler to seek':mode==='keyboard'?(panes[0].d.type===39?'    F/R · Front/rear':
      panes[0].dmg?'    NOISE · NR43 clock':'    ENV · Envelope'):'')
    views.scrollTop=0
    paint()
  }
  for(const [button,name] of [[reg,'registers'],[osc,'scope'],[seq,'studio']]) {
    button.onclick=()=>{
      mode=mode===name?'keyboard':name
      choose(selected)
      previous=-1
      update()
    }
  }
  const span=()=>mode==='studio'?studio.span():0

  function setup() {
    const next=idleLayout(track.chips)
    const same=layout && next.length===layout.length && next.every((d,i)=>d.title===layout[i].title)
    layout=next
    studio.reset(track)
    lastFrames=idleFrames(layout)
    idleRegisters=idleFrames(layout,true)
    if(same) { applyMix();choose(selected);return }
    panes=[]
    tabs.replaceChildren()
    views.replaceChildren(studio.root)
    const solo=layout.length===1
    const dmgOnly=solo && layout[0].type===19
    panel.classList.toggle('single-dmg',dmgOnly)
    const display=layout.map((d,sourceIndex)=>({d,sourceIndex})).sort((a,b)=>chipOrder(a.d.chip,b.d.chip))
    if(!solo) for(const [i,title] of ['All',...display.map(p=>p.d.title)].entries()) {
      const b=element('button',null,title)
      b.type='button'
      b.onclick=()=>choose(i-1)
      tabs.append(b)
    }
    for(const {d,sourceIndex} of display) {
      const dmg=d.type===19
      const wrap=element('section','chip-unit')
      const canvas=element('canvas')
      canvas.setAttribute('role','img')
      const plot=element('canvas','scope-grid'),surface=element('div','channel-surface')
      plot.setAttribute('role','img')
      surface.append(canvas,plot)
      const list=element('div','chip-registers')
      if(!solo) wrap.append(element('h3',null,d.title))
      else tabs.append(element('span'))
      wrap.append(surface,list)
      views.append(wrap)
      panes.push({d,dmg,wrap,canvas,list,plot,surface,sourceIndex,buttons:new Map(),
        register:registerView(loaded,dmg),scopes:scopeView(plot,loaded),
        paint:(dmg?dmgRenderer:voiceRenderer)(canvas,loaded,d)})
    }
    applyMix()
    choose(-1)
  }

  function request() {
    frame=0
    if(!visible() || !audio || !worker) return
    const sample=Math.max(0,Math.floor(audio.currentTime*44100))
    if(!busy && sample!==previous) {
      const forcePage=previous===-1
      previous=sample
      busy=true
      worker.postMessage({sample,span:span(),viewStart:studio.viewStart(),forcePage})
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
      worker=new Worker(new URL('./chip-worker.js?v=keys-1',import.meta.url),{type:'module'})
      worker.onerror=()=>fail(id)
      worker.onmessage=({data})=>{
        if(id!==epoch || disposed) return
        if(data.error) return fail(id)
        busy=false
        if(data.page) studio.page(data.page)
        lastFrames=data.frames
        at=data.sample
        if(Math.abs(at-audio.currentTime*44100)<11025 || audio.paused) paint()
        if(!frame && previous!==Math.floor(audio.currentTime*44100)) request()
      }
      previous=Math.floor(audio.currentTime*44100)
      busy=true
      worker.postMessage({bytes:data,sample:previous,span:span(),viewStart:studio.viewStart()})
      if(!frame && !audio.paused) frame=requestAnimationFrame(request)
    } catch { fail(id) }
  }
  function update() {
    cancelAnimationFrame(frame)
    frame=0
    if(disposed) return
    labels()
    if(!visible()) {releaseOperatorSolo();return}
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
      const armed=player && !audio && currentTrack===track
      mix=mixes.get(player) || (armed?mix:mixer())
      release()
      if(currentTrack) track=currentTrack
      audio=player
      if(audio) applyMix()
      source=vgm
      if(audio) audio.onscope=paint
      update()
      if(open && audio && !dialog.open && panel.getBoundingClientRect().bottom<48)
        bar.scrollIntoView({block:'start'})
    },
    sync:update,
    dispose() {
      studio.dispose()
      releaseOperatorSolo()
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
