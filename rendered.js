// The OPL4 recordings contain a single pass. Reuse the decoded buffer for
// the second pass through the VGM loop, without replaying the introduction.
const rate = 44100

export async function createRecording(context, url, track, signal) {
  const {samples, loop} = track
  if (!Number.isSafeInteger(samples) || samples<=0 || !Number.isSafeInteger(loop) || loop<0 || loop>samples) {
    throw new Error('Invalid recording duration')
  }
  signal?.throwIfAborted()
  const response = await fetch(url,{mode:'same-origin',redirect:'error',signal})
  if (!response.ok) throw new Error('Could not load the OPL4 recording')
  const bytes = await response.arrayBuffer()
  signal?.throwIfAborted()
  let buffer = await context.decodeAudioData(bytes)
  signal?.throwIfAborted()

  // decodeAudioData resamples to the context rate. Keep transport and loop
  // points on the VGM timeline even if rounding loses a fraction of a frame.
  const end = samples/rate
  if (!Number.isFinite(buffer.duration) || Math.abs(buffer.duration-end)>0.1) {
    throw new Error('Recording duration does not match the track')
  }
  const total = samples+loop
  const gain = context.createGain()
  gain.connect(context.destination)
  let source=null, mark=0, started=0, timer, intent=0
  let closed=false, muted=false, volume=1

  function position() {
    if (!source) return mark
    return Math.min(total,mark+Math.max(0,Math.floor((context.currentTime-started)*rate)))
  }

  function detach(ended=false) {
    clearInterval(timer)
    if (!source) return
    source.onended=null
    if (!ended) source.stop()
    source.disconnect()
    source=null
  }

  function finish() {
    detach(true)
    mark=total
    audio.ontimeupdate?.()
    audio.onpause?.()
    audio.onended?.()
  }

  function schedule() {
    const node=context.createBufferSource()
    node.buffer=buffer
    node.connect(gain)
    const second=mark>=samples
    if (loop && !second) {
      node.loop=true
      node.loopStart=(samples-loop)/rate
      node.loopEnd=Math.min(buffer.duration,end)
    }
    node.onended=()=>{ if (source===node) finish() }
    started=context.currentTime
    // Seeking into the second pass plays just its unplayed suffix.
    node.start(started,(second ? mark-loop : mark)/rate)
    source=node
    node.stop(started+(total-mark)/rate)
    timer=setInterval(()=>audio.ontimeupdate?.(),200)
  }

  function fail(error) {
    audio.close()
    audio.onerror?.(error)
  }

  function setGain() {
    gain.gain.value=muted ? 0 : volume
  }

  const audio={
    get paused() { return !source },
    get duration() { return total/rate },
    get currentTime() { return position()/rate },
    set currentTime(seconds) {
      if (closed || !Number.isFinite(seconds)) return
      mark=Math.min(total,Math.max(0,Math.round(seconds*rate)))
      if (source) {
        detach()
        if (mark===total) return finish()
        try { schedule() } catch (error) { return fail(error) }
      }
      audio.ontimeupdate?.()
    },
    get muted() { return muted },
    set muted(value) { muted=Boolean(value); setGain() },
    get volume() { return volume },
    set volume(value) {
      if (Number.isFinite(value)) volume=Math.max(0,Math.min(1,value))
      setGain()
    },
    async play() {
      if (closed) throw new DOMException('Player closed','AbortError')
      if (source) return
      const request=++intent
      if (context.state!=='running') await context.resume()
      if (closed || request!==intent) throw new DOMException('Playback cancelled','AbortError')
      if (mark===total) mark=0
      try { schedule() } catch (error) {
        fail(error)
        throw error
      }
      audio.onplay?.()
      if (source) audio.onplaying?.()
    },
    pause() {
      intent++
      if (!source) return
      mark=position()
      detach()
      audio.onpause?.()
    },
    close() {
      if (closed) return
      closed=true
      mark=position()
      detach()
      gain.disconnect()
      buffer=null
      signal?.removeEventListener('abort',audio.close)
    }
  }
  signal?.addEventListener('abort',audio.close,{once:true})
  return audio
}
