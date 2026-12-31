// SPDX-License-Identifier: GPL-3.0-only
// Normalized diagrams follow Furnace's drawFMEnv, drawGBEnv and drawSSGEnv
// (src/gui/insEdit.cpp). Their x axis is schematic, not a duration in seconds.
// The cursor is an addition driven by the audible sample and chip state.
const ink='#fff', guide='rgba(77,128,204,0.4)', beam='#65e9ff'
const clamp=v=>Math.max(0,Math.min(1,v))
const mix=(a,b,t)=>a+(b-a)*t
const ticks=48, interval=735 // 800 ms of VGM time at 60 columns per second

// A circular strip of actual volume-register writes. Keep this in the chip
// state, so a seek through the VGM log also reconstructs its recent history.
export function volumeHistory(levels=new Uint8Array(ticks),previous=-1,level=0) {
  function advance(sample=0) {
    const tick=Math.floor(sample/interval)
    if(tick-previous>=ticks) levels.fill(level)
    else for(let i=previous+1;i<=tick;i++) levels[i%ticks]=level
    previous=tick
    return tick%ticks
  }
  return {
    copy:()=>volumeHistory(levels.slice(),previous,level),
    write(sample,value) {
      const next=Math.round(clamp(value)*255)
      if(next===level) return
      const column=advance(sample)
      levels[column]=level=next
    },
    read(sample) {
      advance(sample)
      return levels.slice()
    }
  }
}

export function fmShape(op) {
  const {tl,ar,dr,d2r,rr,sl,maxTl=127,maxRate=31,maxRr=15}=op
  const peak=tl/maxTl, s=sl/15, sustain=mix(peak,1,s)
  const a=(1-ar/maxRate)/2, d=a+s*(1-dr/maxRate)/2
  const end=d+(1-s)*(1-d2r/31)/2, release=1-rr/maxRr
  const hold=!d2r || op.hold
  const points=[0,1]
  if(!ar) points.push(end,1)
  else if(!dr && sl) points.push(a,peak,1,peak)
  else points.push(a,peak,d,sustain,hold?1:end,hold?sustain:1)
  return {points,peak,sustain,a,d,end,release,hold,guides:points.length===8}
}

// The chip's knee is measured in attenuation steps. Furnace stretches SL
// to the full height of its schematic, so project each stage separately.
export function fmCursor(op,shape,phase,level) {
  const {a,d,end,peak,sustain,release,hold}=shape
  const loss=1-level/255
  const knee=op.knee??(op.sl===15?31:op.sl)*32/1023
  if(phase===4) return [release*loss,mix(peak,1,loss)]
  if(!op.ar) return null
  if(phase===1) return [a*(1-loss),mix(peak,1,loss)]
  if(!op.dr && op.sl && (phase===2 || phase===3)) return [a,peak]
  if(phase===2) {
    const t=knee?clamp(loss/knee):1
    return [mix(a,d,t),mix(peak,sustain,t)]
  }
  if(phase===3) {
    const t=hold || knee>=1?0:clamp((loss-knee)/(1-knee))
    return [mix(d,end,t),mix(sustain,1,t)]
  }
  return null
}

function dmg(channel,sample,line,mark) {
  const {start,initial,length}=channel.envelope
  const {envDir,envSpd,envVol,on}=channel
  const y=1-initial/15, target=envDir?0:1
  const limit=length===null?1:length/384
  const end=envSpd/7*Math.abs(target-y)
  const x=envSpd?Math.min(limit,end):limit
  const y2=end?mix(y,target,x/end):y
  const points=[0,y,x,y2,limit,y2]
  if(length!==null) points.push(limit,1)
  line(points)
  if(on && start>=0) {
    // NR12/22/42 step at 64 Hz, NRx4 length clocks at 256 Hz.
    // Project the 512 Hz sequencer's current volume onto the preview.
    const elapsed=(sample-start)/44100*(length===null?64/105:256/384)
    const pos=envSpd && end && envVol!==(envDir?15:0)
      ? envSpd/7*Math.abs(envVol-initial)/15
      : Math.max(end,elapsed)
    mark(Math.min(limit,Math.max(0,pos)),1-envVol/15)
  }
}

function ssg(env,line,mark) {
  const {shape,position,level}=env
  const first=shape&4?0.8:0.2, other=1-first
  const hold=!(shape&8) || !!(shape&1)
  const points=[0,first]
  for(let i=1;i<=4;i++) {
    const x=i/4
    const y=(shape&2) && !(i&1)?first:other
    points.push(x,y)
    if(hold) {
      const last=!(shape&8)?0.8:(shape&2)?first:other
      points.push(x,last,1,last)
      break
    }
    if(!(shape&2) && i<4) points.push(x,first)
  }
  line(points)
  mark(hold?Math.min(1,position/4):(position%4)/4,0.8-0.6*level)
}

export function createEnvelopePainter() {
  return (ctx,row,lane,sample,eg,x,y,width,height)=>{
    if(width<2 || height<2) return
    const w=width-1,h=height-1
    const X=t=>x+clamp(t)*w+0.5, Y=t=>y+clamp(t)*h+0.5
    function line(points,color=ink,fill=false) {
      ctx.beginPath()
      ctx.moveTo(X(points[0]),Y(points[1]))
      for(let i=2;i<points.length;i+=2) ctx.lineTo(X(points[i]),Y(points[i+1]))
      if(fill) {
        ctx.fillStyle=color
        ctx.fill()
      } else {
        ctx.lineWidth=1
        // Narrow attacks can otherwise create a long miter over the next row.
        ctx.lineJoin='round'
        ctx.strokeStyle=color
        ctx.stroke()
      }
    }
    function mark(px,py) {
      const mx=Math.round(clamp(px)*w),my=Math.round(clamp(py)*h)
      ctx.fillStyle='rgba(101,233,255,0.65)'
      ctx.fillRect(x+mx,y,1,height)
      ctx.fillStyle=beam
      ctx.fillRect(x+Math.max(0,Math.min(w-2,mx-1)),y+Math.max(0,Math.min(h-1,my-1)),Math.min(3,width),2)
    }
    const env=row.envelope
    if(sample<0) return line([0,1,1,1],guide)
    if(env?.type==='dmg') return dmg(row,sample,line,mark)
    if(env?.type==='ssg') return ssg(env,line,mark)
    if(env?.ops) {
      const status=eg?.[lane*2]??0, phase=status&15
      const index=env.slot??(phase?status>>4:env.preferred)
      const op=env.ops[index]??env.ops[env.preferred]??env.ops[0]
      const shape=fmShape(op)
      const {peak,release,d,sustain,guides}=shape
      line([0,peak,release,1,0,1],guide,true)
      if(guides) line([1,sustain,d,sustain,d,1],guide)
      line(shape.points)
      if(phase && phase<5 && eg.length>lane*2+1) {
        const cursor=fmCursor(op,shape,phase,eg[lane*2+1])
        if(cursor) mark(...cursor)
      }
      return
    }
    if(row.history) {
      const cursor=Math.floor(sample/interval)%ticks
      const levels=row.history
      if(!levels.some(Boolean)) return line([0,1,1,1],guide)
      // Break the strip immediately after the current write head. Joining
      // its newest and oldest levels would draw a non-existent transition.
      for(const [from,to] of [[0,cursor],[cursor+1,ticks-1]]) {
        if(from>=to) continue
        const points=[from/(ticks-1),1-levels[from]/255]
        for(let i=from+1;i<=to;i++) if(levels[i]!==levels[i-1])
          points.push(i/(ticks-1),1-levels[i-1]/255,i/(ticks-1),1-levels[i]/255)
        points.push(to/(ticks-1),1-levels[to]/255)
        line(points,from?'#8696b3':ink)
      }
      mark(cursor/(ticks-1),1-levels[cursor]/255)
      return
    }
    line([0,1,1,1],guide)
  }
}
