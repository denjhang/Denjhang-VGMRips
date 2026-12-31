// SPDX-License-Identifier: GPL-3.0-only
// MDPlayer's binary direction icon and its paired, stepped pan glyphs
// have different encodings. Neither one is derived from the live meters.
import {buffer,keyboardKey,smallText,drawScope,stereoMeter,noteNames} from './dmg-panel.js?v=6'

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
export function voiceRenderer(canvas,img,d) {
  const out=canvas.getContext('2d',{alpha:false})
  const meter=stereoMeter(img)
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
  function channel(label,x,y,s) {
    if(pcmLabel.test(label)) {
      out.drawImage(img.rType_01,16,0,16,8,x,y,16*s,8*s)
      text(label.slice(3),x+16*s,y,s)
    } else text(label,x,y,s)
  }
  function lamp(x,y,on) {
    out.drawImage(img.rNESDMC,on?36:32,0,4,8,x,y,4,8)
  }
  return (rows,narrow,sample,scale,waves,base,displayScale=1)=>{
    const width=narrow?336:448
    const step=narrow?42:14
    const height=(narrow?20:10)+step*rows.length
    if(canvas.width!==width*scale || canvas.height!==height*scale) {
      canvas.width=width*scale
      canvas.height=height*scale
      out.setTransform(scale,0,0,scale,0,0)
      out.imageSmoothingEnabled=false
    }
    out.fillStyle='#000'
    out.fillRect(0,0,width,height)
    const s=narrow?2:1
    text('CH.',narrow?8:0,0,s)
    if(rows.some(r=>r.panType!=='none')) text('PAN',narrow?59:25,0,s)
    text(pwm?'DAC':'FREQ',narrow?108:272,0,s)
    text(quad?'VOL F/R':'VOL',narrow?(quad?153:190):(quad?366:375),0,s)
    text('SCOPE',narrow?226:400,0,s)
    text('NOTE',narrow?282:427,0,s)
    if(!narrow) {
      if(!pwm) text('KEYBOARD',48,0)
      text(quad?'FLAGS 15       0':ymz?'K MD L  TL  PAN':'REGISTERS',295,0)
    }
    for(let i=0;i<rows.length;i++) {
      const r=rows[i],y=(narrow?22:12)+i*step
      const px=narrow?60:26
      channel((quad||ymz||d.type===32)?'PCM'+r.label:r.label,narrow?8:0,y,s)
      drawPan(out,img,r,px,y,s)
      if(quad) drawPan(out,img,r,px+10*s,y,s,true)
      text(r.freq??'',narrow?108:272,y,s)
      const mx=narrow?(quad?153:191):(quad?366:375)
      const mw=narrow?10:5
      meter(out,i*2,r.left,r.right,mx,y-2,mw,narrow?20:12,sample,scale,displayScale)
      if(quad) meter(out,i*2+1,r.rearLeft,r.rearRight,mx+(narrow?34:16),y-2,mw,narrow?20:12,sample,scale,displayScale)
      drawScope(out,waves,base+i,narrow?221:398,y-2,narrow?50:24,narrow?20:12)
      note(r.rawKey??r.key,narrow?278:424,y,s)
      if(!pwm) {
        if(narrow) keyboard(r,8,y+20,320,16)
        else keyboard(r,46,y,224,8)
      } else {
        if(narrow) text(r.detail,8,y+20,2)
        else drawScope(out,waves,base+i,46,y-2,220,12)
      }
      if(narrow) continue
      if(quad) {
        for(let b=0;b<16;b++) lamp(295+b*4,y,r.flags&(1<<(15-b)))
      } else if(ymz) {
        lamp(295,y,r.keyOn)
        lamp(303,y,r.mode&2)
        lamp(307,y,r.mode&1)
        lamp(315,y,r.loop)
        text(hex(r.tl,2),327,y)
        text(hex(r.pan,1),347,y)
      } else text(r.detail.slice(0,17),295,y)
    }
  }
}
