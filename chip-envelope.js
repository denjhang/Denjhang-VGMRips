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

export function fmShape(op,pixels=0) {
  const {tl,ar,dr,d2r,rr,sl,maxTl=127,maxRate=31,maxRr=15}=op
  const peak=tl/maxTl, s=sl/15, sustain=mix(peak,1,s)
  const a=(1-ar/maxRate)/2, d=a+s*(1-dr/maxRate)/2
  const end=d+(1-s)*(1-d2r/31)/2, release=1-rr/maxRr
  const hold=!d2r || op.hold
  const points=[0,1]
  // Furnace's editor draws the release triangle over the attack. For the
  // small playback display, put it after the sounding part so key-off never
  // sends the playhead backwards. Reserve space for sub-pixel D/S segments.
  if(pixels && ar) {
    const step=1/pixels, r=1-Math.min(0.32,4*step+release*0.16)
    const flat=!dr && sl!==0, hasDecay=!!(dr && sl)
    const gap=Math.min(0.18,7*step)
    const attack=Math.min(a,r-gap*(hasDecay?2:1))
    const extra=r-attack-gap*2
    const weight=hold ? 1 : end-d
    const decay=hasDecay ? attack+gap+extra*(d-a)/(d-a+weight || 1) : attack
    const y=flat ? peak : sustain
    // The 8-bit EG often changes by just one or two counts before key-off.
    // Expand these near-peak changes horizontally, keeping the real y value.
    // Sample the same cubic used (in reverse) for the cursor below.
    function curve(x0,y0,x1,y1,rising) {
      if(!rising && x1>x0) {
        // The first column identifies the stage even with zero initial loss.
        x0=Math.min(x0+step,x1)
        points.push(x0,y0)
      }
      if(x0!==x1 && y0!==y1) for(let i=1;i<8;i++) {
        const t=i/8, p=rising ? 1-(1-t)**3 : t**3
        points.push(mix(x0,x1,t),mix(y0,y1,p))
      }
      points.push(x1,y1)
    }
    curve(0,1,attack,peak,true)
    if(hasDecay) curve(attack,peak,decay,y,false)
    curve(decay,y,r,hold || flat ? y : 1,false)
    return {points,peak,sustain:y,a:attack,d:decay,end:r,release:1,releaseStart:r,
      hold:!!(flat || hold),guides:!flat,step}
  }
  if(!ar) points.push(end,1)
  else if(!dr && sl) points.push(a,peak,1,peak)
  else points.push(a,peak,d,sustain,hold?1:end,hold?sustain:1)
  return {points,peak,sustain,a,d,end,release,hold,guides:points.length===8}
}

// The chip's knee is measured in attenuation steps. Furnace stretches SL
// to the full height of its schematic, so project each stage separately.
export function fmCursor(op,shape,phase,level,sample) {
  const {a,d,end,peak,sustain,release,releaseStart=0,hold,step=0}=shape
  const loss=1-level/255
  const knee=op.knee??(op.sl===15?31:op.sl)*32/1023
  if(phase===4) return [mix(releaseStart,release,loss),mix(peak,1,loss)]
  if(!op.ar) return null
  if(phase===1) return [a*(1-(step?Math.cbrt(loss):loss)),mix(peak,1,loss)]
  // There is no level change to follow on a flat D or held S. Project the
  // actual age of this key onto the plateau, approaching its right edge
  // without wrapping or predicting the gate length. Replaying register
  // writes restores the same time origin after any seek, including in EX.
  const flat=!op.dr && op.sl!==0
  if(((phase===2 || phase===3) && flat) || (phase===3 && hold)) {
    const elapsed=op.start>=0 && sample>op.start ? sample-op.start : 0
    // A logarithmic time scale keeps 50 ms attacks and multi-second held
    // notes readable on the same row. The denominator gradually extends
    // the 30-second window for very long holds.
    const age=elapsed/(3*interval)
    const t=Math.log1p(age)/Math.log1p(age+600)
    return [mix((flat?a:d)+step,releaseStart||1,t),flat?peak:sustain]
  }
  const progress=(from,to,t)=>step ? Math.min(to,from+step+(to-from-step)*Math.cbrt(t)) : mix(from,to,t)
  if(phase===2) {
    const t=knee?clamp(loss/knee):1
    return [progress(a,d,t),mix(peak,sustain,t)]
  }
  if(phase===3) {
    const t=knee>=1?0:clamp((loss-knee)/(1-knee))
    return [progress(d,end,t),mix(sustain,1,t)]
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

// The YMZ280B has a gain register, but no ADSR. Use the peak captured before
// scope auto-gain. Look up each block once for all lanes on the chip. Keeping
// history on the audio time axis makes redraws, pauses and seeks deterministic.
export function withPcmPeaks(rows,audio,sample) {
  if(sample<0 || !audio?.envelopeAt) return rows
  const peaks=rows.map(()=>new Uint8Array(ticks))
  for(let i=ticks-1,at=sample;i>=0 && at>=0;i--,at-=interval) {
    const eg=audio.envelopeAt(at)
    if(!eg) continue
    for(let j=0;j<rows.length;j++) {
      const offset=rows[j].lane*2
      if(eg[offset]===0x80) peaks[j][i]=eg[offset+1]
    }
  }
  return rows.map((row,i)=>({...row,r:{...row.r,pcmPeaks:peaks[i]}}))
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
      const shape=fmShape(op,w)
      const {peak,release,releaseStart=0,d,sustain,guides}=shape
      line([releaseStart,peak,release,1,releaseStart,1],guide,true)
      if(guides) line([1,sustain,d,sustain,d,1],guide)
      line(shape.points)
      if(phase && phase<5 && eg.length>lane*2+1) {
        const cursor=fmCursor(op,shape,phase,eg[lane*2+1],sample)
        if(cursor) mark(...cursor)
      }
      return
    }
    if(row.pcmPeaks || row.history) {
      // Scroll from right to left. A fixed write head avoids a full-strip
      // colour change when a register ring buffer wraps every 800 ms.
      const levels=row.pcmPeaks || row.history
      const start=row.pcmPeaks ? 0 : (Math.floor(sample/interval)+1)%ticks
      const points=[]
      let last=1
      line([0,1,1,1],guide)
      if(!levels.some(Boolean)) return
      for(let i=0;i<ticks;i++) {
        const x=i/(ticks-1)
        const level=levels[(i+start)%ticks]/255
        // Give quiet sample tails enough vertical resolution in a 16px row.
        const y=1-(row.pcmPeaks ? Math.sqrt(level) : level)
        if(i && !row.pcmPeaks && last!==y) points.push(x,last)
        points.push(x,y)
        last=y
      }
      line(points)
      if(last<1) mark(1,last)
      return
    }
    line([0,1,1,1],guide)
  }
}
