// SPDX-License-Identifier: GPL-3.0-only
// Constant-grid estimator adapted from VGM Studio's tempo.py. The archive
// observes note changes at 60 Hz rather than the original key-on writes.
const frame=735
const clamp=x=>Math.min(1,Math.max(0,x))
const wrap=(x,period)=>x-Math.round(x/period)*period
const hit=distance=>clamp((1.15-Math.abs(distance))/.7)

function peak(hist,at) {
  let sum=0
  for(let i=Math.floor(at)-1;i<=Math.ceil(at)+1;i++)
    sum+=(hist[i]||0)*Math.max(0,1-Math.abs(i-at)/1.6)
  return sum
}

// Retain half/double-time candidates. Repeated bars and syncopated
// subdivisions can support the pulse even when the beat itself is silent.
function candidates(pairs,gaps) {
  const ranks=[]
  for(let p=18;p<=60;p+=.125) {
    const score=peak(pairs,p)+.8*peak(pairs,2*p)+.4*peak(pairs,3*p)+
      .7*peak(pairs,4*p)+.5*peak(pairs,8*p)+.6*peak(gaps,p)
    if(score>0) ranks.push({p,score})
  }
  ranks.sort((a,b)=>b.score-a.score)
  const chosen=[]
  for(const {p} of ranks) {
    if(chosen.every(q=>Math.abs(p/q-1)>.022)) chosen.push(p)
    if(chosen.length===12) break
  }
  return chosen
}

function fit(times,weights,p,previous) {
  const n=times.length
  // A fraction of a frame per beat becomes several bars of drift. Fit
  // successively longer gaps with two forward-only cursors.
  for(let beats=4;beats*p<times[n-1]-times[0];beats*=4) {
    let delta=0,weight=0
    for(let i=0,j=0;i<n;i++) {
      const target=times[i]+beats*p
      if(target>times[n-1]+2) break
      while(j+1<n && Math.abs(times[j+1]-target)<Math.abs(times[j]-target)) j++
      const diff=times[j]-target
      if(Math.abs(diff)>Math.max(1.6,p*.07)) continue
      const w=Math.min(weights[i],weights[j])
      delta+=w*diff
      weight+=w
    }
    if(weight>=3) p+=delta/(weight*beats)
  }
  // A circular histogram finds the phase across silent lead-ins. Then
  // regress the aligned attacks against their integer beat numbers.
  const bins=new Float64Array(128)
  for(let i=0;i<n;i++) bins[Math.round(times[i]/p*128)&127]+=weights[i]
  let origin=0,max=0
  const radius=Math.ceil(128*.75/p)
  const stable=previous && Math.abs(p*previous.bpm/3600-1)<.01
  for(let i=0;i<128;i++) {
    let count=0
    for(let j=-radius;j<=radius;j++) count+=bins[(i+j)&127]*(radius+1-Math.abs(j))
    if(stable && Math.abs(wrap(i*p/128-previous.origin/frame,p))<1.2) count*=1.18
    if(count>max) {max=count;origin=i*p/128}
  }
  for(let pass=0;pass<3;pass++) {
    let sw=0,sx=0,sy=0,sxx=0,sxy=0
    for(let i=0;i<n;i++) {
      const x=Math.round((times[i]-origin)/p),y=times[i]-origin-x*p
      const w=weights[i]*hit(y/(pass?1:1.5))
      sw+=w;sx+=w*x;sy+=w*y;sxx+=w*x*x;sxy+=w*x*y
    }
    const den=sw*sxx-sx*sx
    if(den<=0) break
    const slope=(sw*sxy-sx*sy)/den
    origin+=(sy-slope*sx)/sw
    p+=slope
  }
  return {p,origin}
}

function evaluate(times,weights,gaps,guess,previous) {
  const {p,origin}=fit(times,weights,guess,previous)
  let sum=0,beat=0,half=0,third=0,quarter=0,alternation=0
  for(let i=0;i<times.length;i++) {
    const t=times[i]-origin,w=weights[i],aligned=w*hit(wrap(t,p))
    sum+=w
    beat+=aligned
    alternation+=Math.round(t/p)%2 ? aligned : -aligned
    half+=w*hit(wrap(t,p/2))
    third+=w*hit(wrap(t,p/3))
    quarter+=w*hit(wrap(t,p/4))
  }
  // Subtract the incidental alignments expected at 60 Hz. Otherwise
  // unrelated dense notes tend to elect the fastest possible grid.
  const corrected=(v,div)=>clamp((v/sum-1.6*div/p)/(1-1.6*div/p))
  const pulse=corrected(beat,1),grid=Math.max(corrected(third,3),corrected(quarter,4))
  const bpm=3600/p,prior=Math.exp(-4*Math.log(bpm/120)**2)
  const repeat=clamp(peak(gaps,p)/sum)
  const score=.27*pulse+.10*Math.max(corrected(half,2),corrected(third,3))+
    .28*grid+.19*repeat+.16*prior-.44*Math.abs(alternation)/sum
  return {p,origin,score,pulse,grid}
}

export function tempoDetector() {
  const times=[],weights=[],tails=[]
  const pairs=new Float64Array(484),gaps=new Float64Array(64)
  let lastCount=0,cached=null
  function append(page) {
    const attacks=new Map()
    for(const [lane,events] of page.lanes.entries()) {
      let prev=tails[lane]
      for(const e of events) {
        const at=page.start+e.start,end=page.start+e.end
        if(end<=at) continue
        if(prev && prev.end===at && prev.key===e.key) {
          prev.end=end
          continue
        }
        const dt=prev?(at-prev.at)/frame:Infinity
        // De-emphasize adjacent pitch changes from slides and vibrato.
        const w=prev?.end===at && dt<3 ? .12 : 1
        if(dt>=3 && dt<=61) gaps[Math.round(dt)]+=w
        attacks.set(at,(attacks.get(at)||0)+w)
        prev={at,end,key:e.key}
      }
      tails[lane]=prev
    }
    // Simultaneous attacks are accents, not separate evidence of elapsed time.
    for(const at of [...attacks.keys()].sort((a,b)=>a-b)) {
      const t=at/frame,w=Math.min(9,attacks.get(at)**1.5)
      for(let j=times.length-1;j>=0;j--) {
        const lag=Math.round(t-times[j])
        if(lag>=pairs.length) break
        pairs[lag]+=Math.min(w,weights[j])
      }
      times.push(t)
      weights.push(w)
    }
  }
  function estimate() {
    const n=times.length,duration=times[n-1]-times[0]
    if(n<6 || duration<90) return null
    if(lastCount===n) return cached
    lastCount=n
    const minimumGrid=Math.max(.38,.78-.01*n)
    const guesses=candidates(pairs,gaps)
    if(cached) guesses.push(3600/cached.bpm)
    const fits=guesses.map(p=>evaluate(times,weights,gaps,p,cached))
      .filter(f=>f.grid>=minimumGrid && f.pulse>=.12 && f.p>=17.95 && f.p<=60.05)
      .sort((a,b)=>b.score-a.score)
    if(!fits.length) return cached=null
    // Avoid switching between two equally plausible metrical levels on
    // each update. Stronger new evidence can still replace an early guess.
    const same=cached && fits.find(f=>Math.abs(f.p*cached.bpm/3600-1)<.015)
    const best=same && same.score>=fits[0].score-.045?same:fits[0]
    const rival=fits.find(f=>Math.abs(f.p/best.p-1)>.02)
    const margin=rival?clamp((best.score-rival.score)/.15):1
    const support=Math.min(1,(n-2)/12,duration/best.p/6)
    const confidence=support*best.grid*(.65+.35*margin)
    if(confidence<.30) return cached=null
    let offset=wrap(best.origin,best.p)
    if(Math.abs(offset)<.05) offset=0
    if(offset<0) offset+=best.p
    return cached={
      bpm:Math.round(3600/best.p*1e5)/1e5,
      origin:Math.round(offset*frame),
      confidence:Math.round(1000*confidence)/1000
    }
  }
  return {append,estimate}
}
