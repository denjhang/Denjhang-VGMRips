// SPDX-License-Identifier: GPL-3.0-only
// DMG display adapted from kuma4649's MDPlayer STBL449 (frmDMG and DrawBuff).
// The original PNG sheets and their license are in ./mdplayer/.
import {createEnvelopePainter} from './chip-envelope.js?v=scope-077032a555b2'

const sheets = ['planeDMG','rFont_01','rFont_02','rFont_03','rKBD_01','rPan_01','rPan2_01',
  'rType_01','rVol_01','rWavGraph','rNESDMC']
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

export const noteNames = ['C ','C#','D ','D#','E ','F ','F#','G ','G#','A ','A#','B ']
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

// Keep peak timing independent of the number of LEDs that fit the panel.
const mixerLevel = level => Math.round(level*44/19)

// Work in whole backing pixels. A black separator must still occupy at least
// one CSS pixel after the canvas is resized, including on high-DPI phones.
export function ledLayout(height,visibleHeight) {
  const ratio=height/Math.max(1,visibleHeight)
  const minGap=Math.max(1,Math.ceil(ratio))
  const minFace=Math.max(2,Math.ceil(2*ratio))
  const count=Math.max(1,Math.min(19,Math.floor((visibleHeight+1)/4),
    Math.floor((height+minGap)/(minFace+minGap))))
  const pitch=Math.floor((height+minGap)/count)
  const gap=Math.max(minGap,Math.round(pitch/4))
  const face=pitch-gap
  const top=Math.floor((height-(count*pitch-gap))/2)
  return {count,pitch,face,top}
}

// DrawBuff.Volume switches from blue to red at steps 18 and 19 of 0..19.
// Reserve a red cell on short meters without rounding level 17 into it.
const redCells=count=>Math.max(1,Math.round(count/10))
export function litLeds(ticks,count) {
  if(ticks<=0) return 0
  const blue=count-redCells(count)
  if(ticks>=mixerLevel(18)) return ticks>=44 ? count : blue+1
  return Math.min(blue,Math.max(1,Math.round(ticks*blue/mixerLevel(17))))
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

export function buffer(width,height) {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d',{alpha:false})
  ctx.imageSmoothingEnabled = false
  return ctx
}

export function artworkSheets() {
  loading ??= artwork().catch(error=>{ loading=null;throw error })
  return loading
}

export function keyboardKey(img) {
  return function key(ctx,n,y,active,offset=32) {
    const type = keyShape[n%12]
    const x = offset+keyX[n%12]+Math.floor(n/12)*28
    const width = type===1?3:4
    ctx.drawImage(img.rKBD_01,type*4+(active?16:0),0,width,8,x,y,width,8)
  }
}

export function stereoMeter(img) {
  const peaks=[]
  // STBL449 rVol_01 stereo tiles start at x=8 (blue) and x=12 (red).
  function meterStrip(width,height,visible) {
    const grid=ledLayout(height,visible)
    const {count,pitch,face,top}=grid
    const strip=buffer(width,height*(count+1))
    const cap=Math.max(1,Math.round(face/3))
    for(let lit=0;lit<=count;lit++) {
      for(let i=0;i<count;i++) {
        const y=lit*height+top+i*pitch
        const on=i>=count-lit
        const tile=on && i<redCells(count)?12:8
        strip.globalAlpha=on?1:0.44
        strip.drawImage(img.rVol_01,tile+1,1,1,1,0,y,width,face)
        if(on) {
          strip.globalAlpha=face===2?0.72:1
          strip.drawImage(img.rVol_01,tile,1,1,1,0,y,width,cap)
        }
      }
    }
    return {...grid,canvas:strip.canvas,width,height,visible}
  }
  let meters
  return (out,index,left,right,x,y,w,h,sample,scale,displayScale)=>{
    const width=w*scale,height=h*scale,visible=Math.floor(h*displayScale)
    if(!meters || meters.height!==height || meters.width!==width || meters.visible!==visible)
      meters=meterStrip(width,height,visible)
    const {count,pitch,face,top}=meters
    let side=index*2
    for(const level of [left,right]) {
      const lit=litLeds(mixerLevel(level),count)
      out.drawImage(meters.canvas,0,lit*height,width,height,x,y,w,h)
      const trackPeak=peaks[side++]??=mixerPeak()
      const peak=litLeds(trackPeak(level,sample),count)
      if(peak>lit) {
        const py=top+(count-peak)*pitch
        const color=peak>count-redCells(count)?13:8
        out.drawImage(img.rVol_01,color,1,1,1,x,y+py/scale,w,face/scale)
      }
      x+=w+Math.ceil(w/2)
    }
  }
}

export function drawScope(ctx,waves,lane,x,y,width,height) {
  const mid=y+Math.floor(height/2)
  ctx.fillStyle='#34445b'
  ctx.fillRect(x,mid,width,1)
  if(!waves || (lane+1)*64>waves.length) return
  let last=mid
  ctx.fillStyle='#86dfff'
  for(let i=0;i<width;i++) {
    const v=waves[lane*64+Math.floor(i*64/width)]
    const py=mid-Math.round(v*(height-2)/256)
    if(i===0) last=py
    if(py!==mid || last!==mid) ctx.fillRect(x+i,Math.min(py,last),1,Math.abs(py-last)+1)
    last=py
  }
}

export function smallText(ctx,img,text,x,y,scale=1) {
  for(const c of text.toUpperCase()) {
    const code=c.charCodeAt(0)-32
    if(code>0 && code<64) ctx.drawImage(img.rFont_03,(code%32)*4,Math.floor(code/32)*8,4,8,x,y,4*scale,8*scale)
    x+=4*scale
  }
}

export function dmgRenderer(canvas,img) {
  const envelope=createEnvelopePainter()
  const master = buffer(336,72)
  const idle = buffer(336,72)
  idle.drawImage(img.planeDMG,0,0)
  const key=keyboardKey(img)
  for(let i=0;i<4;i++) {
    for(let n=0;n<96;n++) key(idle,n,8+i*8,false)
  }
  const meter=stereoMeter(img)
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
  function present(narrow,levels,sample,scale,waves,box,displayScale,rows,eg) {
    const {width,height}=box
    if(canvas.width!==width*scale || canvas.height!==height*scale) {
      canvas.width = width*scale
      canvas.height = height*scale
      out.setTransform(scale,0,0,scale,0,0)
      out.imageSmoothingEnabled = false
    }
    out.fillStyle = '#000'
    out.fillRect(0,0,width,height)
    const part = (x,y,w,h,dx,dy,dw=w,dh=h)=>
      out.drawImage(master.canvas,x,y,w,h,dx,dy,dw,dh)
    const s=narrow?2:1,px=narrow?108:73,fx=narrow?128:316
    const ex=narrow?163:334,mx=narrow?206:390,sx=narrow?231:408,nx=narrow?283:436
    part(0,0,24,8,0,0,24*s,8*s)
    part(24,0,12,8,narrow?104:px,0,12*s,8*s)
    part(256,0,16,8,narrow?132:fx,0,16*s,8*s)
    smallText(out,img,'ENV',ex+3,0,s)
    smallText(out,img,'VOL',narrow?203:mx,0,s)
    smallText(out,img,'SCOPE',sx,0,s)
    part(312,0,24,8,nx,0,24*s,8*s)
    for(let i=0;i<4;i++) {
      const y=8+i*8,dest=box.y(i),top=dest-(narrow?4:5),h=narrow?24:18
      const {r,lane}=rows[i]
      part(0,y,24,8,0,dest,24*s,8*s)
      part(24,y,8,8,px,dest,8*s,8*s)
      part(256,y,16,8,fx,dest,16*s,8*s)
      envelope(out,r,lane,sample,eg,ex,top+1,mx-ex-3,h-2)
      meter(out,i,levels[i].left,levels[i].right,mx,top,narrow?8:5,h,sample,scale,displayScale)
      drawScope(out,waves,lane,sx,top,narrow?48:26,h)
      part(312,y,24,8,nx,dest,24*s,8*s)
      if(narrow) part(32,y,224,8,0,dest+26,336,16)
      else part(32,y,224,8,90,dest)
    }
    const ry=box.top+4*box.step+2
    if(!narrow) {
      part(0,40,320,32,70,ry)
      for(const x of [93,157,233]) divider(70+x,ry+1,1,30)
      return
    }
    part(0,40,160,32,8,ry,320,64)
    part(160,40,160,32,8,ry+70,320,64)
    // The SQR 2 / WAVE boundary becomes horizontal in the two-row layout.
    divider(8+93*2,ry+2,2,60)
    divider(8,ry+66,320,2)
    divider(8+(233-160)*2,ry+72,2,60)
  }
  return (rows,narrow,sample,scale,waves,box,displayScale=1,eg,state)=>{
    master.drawImage(idle.canvas,0,0)
    const levels = state.channels.map(channel)
    for(let i=0;i<32;i++) {
      const v = state.wave[i]
      tile(img.rWavGraph,Math.min(v,8),0,1,8,168+i,58)
      tile(img.rWavGraph,Math.max(v-8,0),0,1,8,168+i,50)
    }
    present(narrow,levels,sample,scale,waves,box,displayScale,rows,eg)
  }
}

export const silence = {
  channels:Array.from({length:4},()=>({pan:0,freq:0,envVol:0,level:0,pc:0})),
  wave:new Uint8Array(32)
}
