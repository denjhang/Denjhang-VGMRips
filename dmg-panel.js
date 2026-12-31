// SPDX-License-Identifier: GPL-3.0-only
// DMG display adapted from kuma4649's MDPlayer STBL449 (frmDMG and DrawBuff).
// The original PNG sheets and their license are in ./mdplayer/.
import {createDmgState} from './dmg-state.js?v=2'

const sheets = ['planeDMG','rFont_01','rFont_02','rFont_03','rKBD_01','rPan_01',
  'rType_01','rFader','rWavGraph','rNESDMC']
let loading
async function artwork() {
  const images = await Promise.all(sheets.map(async name=>{
    const image = new Image()
    image.src = new URL('./mdplayer/'+name+'.png',import.meta.url).href
    await image.decode()
    return [name,image]
  }))
  return Object.fromEntries(images)
}

const noteNames = ['C ','C#','D ','D#','E ','F ','F#','G ','G#','A ','A#','B ']
const keyX = [0,2,4,6,8,12,14,16,18,20,22,24]
const keyShape = [0,1,2,1,3,0,1,2,1,2,1,3]
// frmDMG searches for the closest frequency in Hz, starting at C1.
// It uses the same register-to-key convention for the two squares and WAVE.
const pitches = Array.from({length:97},(_,i)=>440 * 2**((i-45)/12))
const pitchMap = Uint8Array.from({length:2048},(_,reg)=>{
  const hz = 131072/(2048-reg)
  let n = 0
  while(n<96 && hz>(pitches[n]+pitches[n+1])/2) n++
  return n
})

// NR43 divides the shift clock by (divisor || 1/2) * 2^(shift+1).
// The clock spans almost 19 octaves. Use the whole keyboard as a log scale
// so fast hits do not all pile up on the highest key. Width affects timbre.
export function noiseKey(divisor,shift) {
  const octaves = shift + Math.log2(divisor ? divisor*2 : 1)
  return 95-Math.round(octaves*95/(15+Math.log2(14)))
}

export function channelReadout(c,index) {
  const level = index===2 ? (c.level ? (19 >> (c.level-1))*19 : 0) : c.envVol*16
  const volume = c.on ? Math.min(19,Math.floor(level/10)) : 0
  const left = (c.pan&2) ? volume : 0
  const right = (c.pan&1) ? volume : 0
  const key = !(left||right) ? -1 : index===3 ? noiseKey(c.freq,c.pc) : pitchMap[c.freq&2047]
  return {left,right,key,note:key<0?'   ':noteNames[key%12]+(1+Math.floor(key/12))}
}

// MDPlayer STBL449, DrawBuff.MixerVolume / drawMixerVolumeP. Each light
// is a 2x1 sprite at x=24. Keep whole light/gap pairs on small displays.
const mixerLevel = level => Math.round(level*44/19)
export function mixerRows(level, height=44) {
  const rows=new Uint8Array(height).fill(10)
  const lit=level ? Math.max(1,Math.floor(mixerLevel(level)*height/88)) : 0
  for(let y=height-2; y>=height-2*lit; y-=2) {
    rows[y]=y*44<8*height ? 8 : 9
  }
  return rows
}

// frmMixer2 holds each peak for 30 frames, then drops one step per frame.
// Use the audio clock so refresh rate, pauses and seeks don't change the hold.
export function mixerPeak() {
  let last=-1, peak=0, hold=0
  return (level,sample)=>{
    const tick=Math.floor(sample/735)
    if (tick<last || sample<0) peak=0
    else peak=Math.max(0,peak-Math.max(0,tick-Math.max(last,hold)))
    const value=mixerLevel(level)
    if (value>=peak) {
      peak=value
      hold=tick+30
    }
    last=tick
    return peak
  }
}

function buffer(width,height) {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d',{alpha:false})
  ctx.imageSmoothingEnabled = false
  return ctx
}

function renderer(canvas,img) {
  const master = buffer(336,72)
  const idle = buffer(336,72)
  idle.drawImage(img.planeDMG,0,0)
  function key(ctx,n,y,active) {
    const type = keyShape[n%12]
    const x = 32+keyX[n%12]+Math.floor(n/12)*28
    const width = type===1?3:4
    ctx.drawImage(img.rKBD_01,type*4+(active?16:0),0,width,8,x,y,width,8)
  }
  for(let i=0;i<4;i++) {
    for(let n=0;n<96;n++) key(idle,n,8+i*8,false)
  }
  const peaks=Array.from({length:8},mixerPeak)
  function meterStrip(height) {
    const strip=buffer(2,height*20)
    for(let level=0;level<20;level++) {
      const rows=mixerRows(level,height)
      for(let y=0;y<height;y++)
        strip.drawImage(img.rFader,24,rows[y],2,1,0,level*height+y,2,1)
    }
    return strip.canvas
  }
  let meters
  function tile(image,sx,sy,w,h,x,y) {
    master.drawImage(image,sx,sy,w,h,x,y,w,h)
  }
  function font(x,y,value,width=4,red=false) {
    const image = width===4 ? img.rFont_03 : red ? img.rFont_02 : img.rFont_01
    for(const char of value) {
      const offset = (char.charCodeAt(0)-32)*width
      tile(image,offset%128,Math.floor(offset/128)*8,width,8,x,y)
      x+=width
    }
  }
  function number(x,y,n,digits=1) {
    font(x,y,String(n??0).padStart(digits,'0'))
  }
  function lamp(x,y,on) {
    tile(img.rNESDMC,on?36:32,0,4,8,x,y)
  }
  function channel(c,i) {
    const y = (i+1)*8
    const v = channelReadout(c,i)
    if(i<2) {
      tile(img.rType_01,48,8,16,8,0,y)
      font(16,y,String(i+1),8)
    } else if(i===2) tile(img.rType_01,112,0,16,8,0,y)
    else tile(img.rType_01,96,8,24,8,0,y)
    tile(img.rPan_01,c.pan*8,0,8,8,24,y)
    if(v.key>=0 && v.key<96) key(master,v.key,y,true)
    font(312,y,v.note,8,true)
    const freq = i===3 ? (c.pc<<4)|(c.poly?8:0)|c.freq : c.freq&2047
    font(260,y,freq.toString(16).toUpperCase().padStart(3,'0'))
    if(i===3) {
      tile(img.planeDMG,256,8,4,8,256,y)
      number(316,40,c.freq)
      lamp(316,48,c.poly)
      number(312,56,c.pc,2)
    }
    const x = [60,152,228,288][i]
    lamp(x,40,c.cc)
    lamp(x,48,c.ini)
    if(i===2) {
      number(220,56,c.len,3)
      number(228,64,c.level)
    } else {
      const env = [28,120,0,260][i]
      number(env,48,c.envSpd)
      number(env-4,56,c.envVol,2)
      lamp(env,64,c.envDir)
      number(x-4,64,c.len,2)
      if(i<2) number(x,56,c.duty)
      if(i===0) {
        number(88,48,c.sweepTime)
        lamp(88,56,c.sweepDec)
        number(88,64,c.sweepShift)
      }
    }
    return v
  }
  const out = canvas.getContext('2d',{alpha:false})
  // Keep the dividers on the pixel grid, in the blank columns between
  // register groups. Use the LED blue and a small ice-blue cap at each end.
  function divider(x,y,w,h) {
    const cap = Math.min(w,h)
    out.fillStyle = '#3b2dee'
    out.fillRect(x,y,w,h)
    out.fillStyle = '#a3adff'
    out.fillRect(x,y,cap,cap)
    out.fillRect(x+w-cap,y+h-cap,cap,cap)
  }
  // Compose the narrow panel from the very same frame. Keep all 96 keys,
  // and give the two pairs of parameter groups their own rows.
  function present(narrow,levels,sample,scale) {
    const width = narrow?336:320
    const height = narrow?328:96
    const rows=Math.min(44,(narrow?20:12)*scale)
    if(canvas.width!==width*scale || !meters) {
      canvas.width = width*scale
      canvas.height = height*scale
      out.setTransform(scale,0,0,scale,0,0)
      out.imageSmoothingEnabled = false
      meters=meterStrip(rows)
    }
    out.fillStyle = '#000'
    out.fillRect(0,0,width,height)
    const part = (x,y,w,h,dx,dy,dw=w,dh=h)=>
      out.drawImage(master.canvas,x,y,w,h,dx,dy,dw,dh)
    function bars(i,x,y,w,h) {
      const v = levels[i]
      let side=i*2
      for(const level of [v.left,v.right]) {
        out.drawImage(meters,0,level*rows,2,rows,x,y,w,h)
        const peak=peaks[side++](level,sample)
        if(peak && (rows===44 || peak>mixerLevel(level))) {
          const top=rows===44 ? 44-peak : Math.min(rows-2,Math.round((44-peak)*rows/88)*2)
          const dy=top*h/rows
          out.drawImage(img.rFader,24,peak>36?8:9,2,1,x,y+dy,w,h/rows)
        }
        x+=w+Math.ceil(w/2)
      }
    }
    if(!narrow) {
      part(0,0,288,8,0,0)
      part(312,0,24,8,296,0)
      for(let i=0;i<4;i++) {
        const y = 12+i*13
        part(0,8+i*8,272,8,0,y)
        bars(i,274,y-2,5,12)
        part(312,8+i*8,24,8,296,y)
      }
      part(0,40,320,32,0,64)
      for(const x of [93,157,233]) divider(x,65,1,30)
      return
    }
    part(0,0,36,8,8,0,72,16)
    part(256,0,16,8,108,0,32,16)
    part(272,0,16,8,188,0,32,16)
    part(312,0,24,8,278,0,48,16)
    for(let i=0;i<4;i++) {
      const y = 8+i*8
      const dest = 22+i*42
      part(0,y,32,8,8,dest,64,16)
      part(256,y,16,8,108,dest,32,16)
      bars(i,191,dest-2,10,20)
      part(312,y,24,8,278,dest,48,16)
      part(32,y,224,8,8,dest+20,320,16)
    }
    part(0,40,160,32,8,192,320,64)
    part(160,40,160,32,8,262,320,64)
    // The SQR 2 / WAVE boundary becomes horizontal in the two-row layout.
    divider(8+93*2,194,2,60)
    divider(8,258,320,2)
    divider(8+(233-160)*2,264,2,60)
  }
  return (state,narrow,sample,scale)=>{
    master.drawImage(idle.canvas,0,0)
    const levels = state.channels.map(channel)
    for(let i=0;i<32;i++) {
      const v = state.wave[i]
      tile(img.rWavGraph,Math.min(v,8),0,1,8,168+i,58)
      tile(img.rWavGraph,Math.max(v-8,0),0,1,8,168+i,50)
    }
    present(narrow,levels,sample,scale)
  }
}

const silence = {
  channels:Array.from({length:4},()=>({pan:0,freq:0,envVol:0,level:0,pc:0})),
  wave:new Uint8Array(32)
}

export function createDmgPanel(bar,open,remember) {
  const panel = document.createElement('section')
  panel.className = 'dmg-panel'
  panel.innerHTML = `
    <div class="dmg-head">
      <button type="button" class="dmg-toggle" aria-controls="dmg-screen">
        <span class="dmg-chevron" aria-hidden="true"></span>
        DMG Keyboard
        <small class="dmg-status"></small>
      </button>
      <button type="button" class="dmg-zoom">
        <svg aria-hidden="true" viewBox="0 0 20 20"><path d="M3 8V3H8 M12 3H17V8 M17 12V17H12 M8 17H3V12"/></svg>
      </button>
    </div>
    <div id="dmg-screen">
      <canvas width="320" height="96" role="img"
        aria-label="Game Boy channel keyboards, left and right levels, envelopes, sweep, wave RAM and noise settings"></canvas>
      <div class="dmg-caption"><span>NOISE keys follow the NR43 clock</span><a href="./mdplayer/NOTICE.txt" target="_blank" rel="noopener">MDPlayer</a></div>
    </div>`
  const screen = panel.querySelector('#dmg-screen')
  const canvas = panel.querySelector('canvas')
  const status = panel.querySelector('.dmg-status')
  const toggle = panel.querySelector('.dmg-toggle')
  const zoom = panel.querySelector('.dmg-zoom')
  const dialog = document.createElement('dialog')
  dialog.className = 'dmg-dialog'
  dialog.setAttribute('aria-label','Game Boy player')
  const marker = document.createComment('player')
  let audio=null, bytes=null, source=null, paint=null, previous=-1, frame=0
  let narrow=false, scale=1, disposed=false, failed=false, requested=false

  function draw() {
    frame=0
    if(disposed || !open || panel.hidden || document.hidden || !paint || failed) return
    // The decoder buffers up to four seconds ahead. Only the Web Audio playhead
    // follows the sound actually scheduled, including pauses and reverse seeks.
    const sample = audio ? Math.round(audio.currentTime*44100) : 0
    if(sample!==previous) {
      try {
        if(bytes && !source) source = createDmgState(bytes,2)
        paint(source ? source.at(sample) : silence,narrow,source ? sample : -1,scale)
        previous=sample
      } catch {
        failed=true
        status.textContent='Unavailable'
        paint(silence,narrow,-1,scale)
        return
      }
    }
    if(audio && !audio.paused) frame=requestAnimationFrame(draw)
  }
  function update() {
    cancelAnimationFrame(frame)
    if(disposed || panel.hidden) return
    const label = failed?'Unavailable':!audio?'Ready':audio.paused?'Paused':'Live'
    if(status.textContent!==label) status.textContent=label
    status.classList.toggle('is-live',!failed && !!audio && !audio.paused)
    if(!open || document.hidden) return
    if(!requested) {
      requested=true
      loading ??= artwork()
      loading.then(images=>{
        if(disposed) return
        paint = renderer(canvas,images)
        update()
      }).catch(()=>{
        loading=null
        failed=true
        status.textContent='Artwork unavailable'
      })
    }
    draw()
  }
  function setOpen(value) {
    open=value
    screen.hidden=!open
    toggle.setAttribute('aria-expanded',String(open))
    zoom.hidden=!open
    previous=-1
    update()
  }
  function zoomLabel() {
    zoom.title=dialog.open?'Exit enlarged view':'Enlarge keyboard'
    zoom.setAttribute('aria-label',zoom.title)
    zoom.querySelector('path').setAttribute('d',dialog.open?
      'M3 8H8V3 M12 3V8H17 M17 12H12V17 M8 17V12H3':
      'M3 8V3H8 M12 3H17V8 M17 12V17H12 M8 17H3V12')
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
  const resize = new ResizeObserver(([entry])=>{
    if(!entry.contentRect.width) return
    narrow=entry.contentRect.width<525
    // Reserve enough backing pixels for the original 22 lamps when possible.
    const pixels=canvas.getBoundingClientRect().width*window.devicePixelRatio
    scale=Math.max(1,Math.min(narrow?3:4,Math.floor(pixels/(narrow?336:320))))
    previous=-1
    update()
  })
  bar.append(panel)
  resize.observe(screen)
  document.addEventListener('visibilitychange',update)
  zoomLabel()
  setOpen(open)
  return {
    bind(player,vgm) {
      audio=player
      bytes=vgm
      previous=-1
      source=null
      failed=false
      update()
      if(open && audio && !dialog.open && panel.getBoundingClientRect().bottom<48)
        bar.scrollIntoView({block:'start'})
    },
    sync:update,
    dispose() {
      disposed=true
      cancelAnimationFrame(frame)
      resize.disconnect()
      document.removeEventListener('visibilitychange',update)
      shrink()
      panel.remove()
      source=bytes=audio=null
    }
  }
}
