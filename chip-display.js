// SPDX-License-Identifier: GPL-3.0-only
// MDPlayer's binary direction icon and its paired, stepped pan glyphs
// have different encodings. Neither one is derived from the live meters.
import {buffer,keyboardKey,smallText,drawScope,stereoMeter,noteNames} from './dmg-panel.js?v=scope-077032a555b2'
import {createEnvelopePainter} from './chip-envelope.js?v=scope-077032a555b2'

export function drawPan(ctx,img,row,x,y,scale=1,rear=false) {
  if(row.panType==='steps') {
    const left=rear ? row.rearPanLeft : row.panLeft
    const right=rear ? row.rearPanRight : row.panRight
    ctx.drawImage(img.rPan2_01,left*4,0,4,8,x,y,4*scale,8*scale)
    ctx.drawImage(img.rPan2_01,right*4,0,4,8,x+4*scale,y,4*scale,8*scale)
  } else if(row.panType==='binary') {
    ctx.drawImage(img.rPan_01,row.pan*8,0,8,8,x,y,8*scale,8*scale)
  }
}
const hex=(n,len=4)=>n.toString(16).toUpperCase().padStart(len,'0')
const pcmLabel=/^PCM\d+$/
export function drawChannel(out,img,label,x,y,s=1) {
  if(pcmLabel.test(label)) {
    out.drawImage(img.rType_01,16,0,16,8,x,y,16*s,8*s)
    smallText(out,img,label.slice(3),x+16*s,y,s)
  } else if(/^(FM|EX)\d$/.test(label)) {
    if(label.startsWith('FM')) out.drawImage(img.rType_01,0,0,16,8,x,y,16*s,8*s)
    else smallText(out,img,'EX',x,y,s)
    const offset=label.startsWith('FM')?16:8
    const code=label.charCodeAt(2)-32
    out.drawImage(img.rFont_01,(code%16)*8,(code>>4)*8,8,8,x+offset*s,y,8*s,8*s)
  } else smallText(out,img,label,x,y,s)
}
export function voiceRenderer(canvas,img,d) {
  const out=canvas.getContext('2d',{alpha:false})
  const meter=stereoMeter(img)
  const envelope=createEnvelopePainter()
  const key=keyboardKey(img)
  const white=buffer(420,8), keys=buffer(420,8)
  for(let i=0;i<180;i++) key(white,i,0,false,0)
  const quad=d.chip==='C352',ymz=d.chip==='YMZ280B',pwm=d.chip==='PWM'
  const text=(value,x,y,size=1)=>smallText(out,img,String(value),x,y,size)
  function note(n,x,y,s) {
    if(n==null || n<0) return
    const name=noteNames[n%12]+(1+Math.floor(n/12))
    let unit=name.length>3 ? 6 : 8
    for(const c of name) {
      const a=c.charCodeAt(0)-32
      out.drawImage(img.rFont_02,(a%16)*8,(a>>4)*8,8,8,x,y,unit*s,8*s)
      x+=unit*s
    }
  }
  function keyboard(r,x,y,w,h) {
    const n=r.rawKey??r.key
    const len=r.rawKey==null ? 224 : 420
    keys.drawImage(white.canvas,0,0)
    if(n>=0) key(keys,n,0,true,0)
    out.drawImage(keys.canvas,0,0,len,8,x,y,w,h)
  }
  function lamp(x,y,on) {
    out.drawImage(img.rNESDMC,on?36:32,0,4,8,x,y,4,8)
  }
  return (rows,narrow,sample,scale,waves,box,displayScale=1,eg)=>{
    const {width,height}=box
    if(canvas.width!==width*scale || canvas.height!==height*scale) {
      canvas.width=width*scale
      canvas.height=height*scale
      out.setTransform(scale,0,0,scale,0,0)
      out.imageSmoothingEnabled=false
    }
    out.fillStyle='#000'
    out.fillRect(0,0,width,height)
    const s=narrow?2:1
    const px=narrow?108:73,fx=narrow?(quad?146:128):319
    const ex=narrow?(quad?180:163):(quad?402:410)
    const mx=narrow?(quad?216:206):(quad?437:451)
    const sx=narrow?(quad?253:231):471
    text('CH.',0,0,s)
    if(rows.some(({r})=>r.panType!=='none')) text('PAN',narrow?104:px,0,s)
    text(pwm?'DAC':'FREQ',narrow && !quad?132:fx,0,s)
    text('ENV',ex+3,0,s)
    text(quad?(narrow?'F/R':'VOL F/R'):'VOL',narrow && !quad?203:mx,0,s)
    text(narrow && quad?'OSC':'SCOPE',sx,0,s)
    text('NOTE',narrow?283:502,0,s)
    if(!narrow) {
      if(!pwm) text('KEYBOARD',93,0)
      text(quad?'FLAGS 15       0':ymz?'K MD L  TL  PAN':'REGISTERS',337,0)
    }
    for(let i=0;i<rows.length;i++) {
      const {r,index,lane,label}=rows[i],y=box.y(i)
      drawChannel(out,img,label,0,y,s)
      drawPan(out,img,r,px,y,s)
      if(quad) drawPan(out,img,r,px+10*s,y,s,true)
      text(r.freq??'',fx,y,s)
      const mw=narrow?(quad?6:8):5,top=y-(narrow?4:5),h=narrow?24:18
      envelope(out,r,lane,sample,eg,ex,top+1,mx-ex-3,h-2)
      meter(out,index*2,r.left,r.right,mx,top,mw,h,sample,scale,displayScale)
      if(quad) meter(out,index*2+1,r.rearLeft,r.rearRight,mx+(narrow?18:16),top,mw,h,sample,scale,displayScale)
      drawScope(out,waves,lane,sx,top,narrow?(quad?26:48):27,h)
      note(r.rawKey??r.key,narrow?283:502,y,s)
      if(!pwm) {
        if(narrow) keyboard(r,0,y+26,336,16)
        else keyboard(r,93,y,224,8)
      } else {
        if(narrow) text(r.detail,8,y+26,2)
        else drawScope(out,waves,lane,93,top,220,h)
      }
      if(narrow) continue
      if(quad) {
        for(let b=0;b<16;b++) lamp(337+b*4,y,r.flags&(1<<(15-b)))
      } else if(ymz) {
        lamp(337,y,r.keyOn)
        lamp(345,y,r.mode&2)
        lamp(349,y,r.mode&1)
        lamp(357,y,r.loop)
        text(hex(r.tl,2),369,y)
        text(hex(r.pan,1),389,y)
      } else text(r.detail.slice(0,17),337,y)
    }
  }
}
