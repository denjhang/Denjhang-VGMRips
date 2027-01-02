// SPDX-License-Identifier: GPL-3.0-only
import {smallText} from './dmg-panel.js?v=scope-077032a555b2'
import {drawChannel} from './chip-display.js?v=scope-077032a555b2'
import {scopeWidth} from './chip-layout.js?v=keys-1'
import {channelQuiet} from './chip-view.js?v=keys-1'

export function registerLines(row,index,dmg) {
  if(dmg) {
    const r=row,bit=v=>Number(!!v)
    const lines=['FREQ '+r.freq+' PAN '+r.pan+' ON '+bit(r.on),
      'CC '+bit(r.cc)+' INI '+bit(r.ini)+' LEN '+r.len]
    if(index===2) lines.push('LEVEL '+r.level)
    else lines.push('VOL '+r.envVol+' SPD '+r.envSpd+' DIR '+bit(r.envDir)+
      (index===3?' POLY '+bit(r.poly)+' PC '+r.pc:' DUTY '+r.duty))
    if(!index) lines.push('SWEEP TIME '+r.sweepTime+' DEC '+bit(r.sweepDec)+' SHIFT '+r.sweepShift)
    return lines
  }
  const pan=row.panType==='steps' ? ' PAN '+row.panLeft+'/'+row.panRight+
    (row.rearPanLeft!=null ? ' REAR '+row.rearPanLeft+'/'+row.rearPanRight : '') : ''
  return [row.detail+pan,...row.params].map(line=>line.replace(/\bFM0(\d)\b/g,'FM$1'))
}

// Keep the fixed-width operator matrix intact, wrap other fields at spaces.
export function wrapRegisters(lines,columns) {
  const result=[]
  for(let line of lines) {
    while(line.length>columns) {
      let end=line.lastIndexOf(' ',columns)
      if(end<=0) end=columns
      result.push(line.slice(0,end))
      line=line.slice(end).trimStart()
    }
    result.push(line)
  }
  return result
}

export function registerView(img,dmg) {
  const cache=new WeakMap()
  return (surface,entry,width)=>{
    const {r,label,index}=entry
    const lines=registerLines(r,index,dmg)
    const canvas=surface.firstChild
    const size=width>=940 ? 3:2
    const w=Math.max(39*4*size,Math.round(width))
    const old=cache.get(canvas)
    const content=lines.join('\n')
    if(old && old.label===label && old.content===content && old.w===w) return old
    const head=18*size, offset=60*size
    const first=lines[0].length*4*size+offset<=w-4
    const body=wrapRegisters(first?lines.slice(1):lines,Math.floor((w-8)/(size*4)))
    const h=head+body.length*size*10+4
    const ctx=canvas.getContext('2d',{alpha:false})
    if(canvas.width!==w || canvas.height!==h) {
      canvas.width=w
      canvas.height=h
      ctx.imageSmoothingEnabled=false
    }
    ctx.fillStyle='#000'
    ctx.fillRect(0,0,w,h)
    drawChannel(ctx,img,label,2,5*size,size)
    if(first) smallText(ctx,img,lines[0],offset,5*size,size)
    for(let i=0;i<body.length;i++) smallText(ctx,img,body[i],4,head+i*10*size,size)
    canvas.setAttribute('aria-label',label+' '+content)
    const state={w,h,content,label,buttons:[26*size,size,32*size,16*size]}
    cache.set(canvas,state)
    return state
  }
}

// Modizer's DrawOscilloMultiple balances vertical stacks, flowing down each
// column before moving right. Keep a full touch target beside every label.
export function scopeGrid(count,width,height,split=false) {
  const maxCols=Math.min(count,Math.max(1,Math.floor(width/138)))
  let cols=1
  while(cols<maxCols && width/cols>2.1*height/Math.ceil(count/cols)) cols++
  // FM3 and its three extended operators share a single column.
  const stops=[]
  for(let i=1;i<=cols;i++) {
    let end=Math.floor(count*i/cols)
    if(split && end>2 && end<6) end=end<4?2:6
    if(end!==stops.at(-1)) stops.push(end)
  }
  cols=stops.length
  const w=Math.floor(width/cols),rows=Math.max(...stops.map((end,i)=>end-(stops[i-1]||0)))
  const total=Math.max(rows*86,Math.min(rows*170,Math.floor(height)))
  const cells=[]
  for(let c=0;c<cols;c++) {
    const n=stops[c]-cells.length
    for(let i=0;i<n;i++) cells.push({x:c*w,y:Math.floor(i*total/n),w,
      h:Math.floor((i+1)*total/n)-Math.floor(i*total/n)})
  }
  return {width:w*cols,height:total,cells}
}

const traceColors=['#56efff','#ffc858','#98f575','#ef92ff']
export function scopeView(canvas,img) {
  const out=canvas.getContext('2d',{alpha:false})
  return (rows,waves,grid,chipIndex,mix)=>{
    const {width,height,cells}=grid
    const ratio=Math.min(2,window.devicePixelRatio || 1)
    if(canvas.width!==Math.round(width*ratio) || canvas.height!==Math.round(height*ratio)) {
      canvas.width=Math.round(width*ratio)
      canvas.height=Math.round(height*ratio)
      out.setTransform(ratio,0,0,ratio,0,0)
      out.imageSmoothingEnabled=false
    }
    out.fillStyle='#030509'
    out.fillRect(0,0,width,height)
    for(let i=0;i<rows.length;i++) {
      const {lane,label}=rows[i],{x,y,w,h}=cells[i]
      out.strokeStyle='#273345'
      out.lineWidth=1
      out.strokeRect(x+0.5,y+0.5,w-1,h-1)
      drawChannel(out,img,label,x+5,y+11,2)
      const half=(h-38)/2,mid=y+34+half
      // Silence is only the dim zero reference. Do not overpaint it with
      // the channel colour when audio is missing or a voice rests.
      const left=x+5,right=x+w-5
      out.fillStyle='#34445b'
      out.fillRect(left,Math.floor(mid),right-left,1)
      const base=lane*scopeWidth
      if(!waves || base+scopeWidth>waves.length) continue
      out.strokeStyle=channelQuiet(mix,lane) ? '#718098' : traceColors[chipIndex%traceColors.length]
      out.lineWidth=1.6
      out.lineJoin='round'
      out.beginPath()
      let drawing=false
      for(let j=1;j<scopeWidth;j++) {
        const prev=waves[base+j-1],next=waves[base+j]
        if(!prev && !next) { drawing=false; continue }
        const step=(right-left)/(scopeWidth-1)
        if(!drawing) out.moveTo(left+(j-1)*step,mid-prev*half/128)
        out.lineTo(left+j*step,mid-next*half/128)
        drawing=true
      }
      out.stroke()
    }
  }
}
