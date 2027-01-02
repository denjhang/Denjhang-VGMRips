import {scopeStep,scopeWidth} from '../chip-layout.js?v=keys-1'
const rate = 44100
// Normally keep 100 ms in flight. If the main thread misses deadlines,
// allow up to 300 ms to ride out stalls. Each block is still only 1/30 s.
const normalDepth = 3, maxDepth = 9, block = 2 * scopeStep
// Keep the last 48 envelope columns plus the register worker's display lag.
// This does not extend the scheduled audio queue.
const traceWindow = 72 * scopeStep

export function createStream(context, bytes, {onended, onerror, onstatus} = {}) {
  if (!(bytes instanceof Uint8Array) || bytes.length < 64 || bytes.length > 32 * 1024 * 1024) {
    throw new Error('Invalid VGM length')
  }
  const header = new DataView(bytes.buffer, bytes.byteOffset, bytes.length)
  if (header.getUint32(0, true) !== 0x206d6756) throw new Error('Invalid VGM file')
  let total = header.getUint32(0x18, true)
  if (header.getUint32(0x1c,true)) total += header.getUint32(0x20,true)
  const worker = new Worker(new URL('./stream-worker.js?v=op4-9c251191fa97', import.meta.url), {type: 'module'})
  const gain = context.createGain()
  gain.connect(context.destination)
  const queue = []
  const traces = []
  let ready = false, closed = false, paused = true, muted = false, volume = 1
  const pending = new Set()
  let mark = 0, origin = null, serial = 0, depth = normalDepth, status = ''
  let nextRead = 0
  let timer, starting, wantFrame=false
  const initTimer=setTimeout(()=>fail(new Error('Decoder startup timed out. Press Play to retry.')),20000)
  let maskLo = 0, maskHi = 0

  function report(text) {
    if (text === status) return
    status = text
    onstatus?.(text)
  }

  function position() {
    if (origin === null || !queue.length) return mark
    const elapsed = Math.floor((context.currentTime - origin) * rate)
    return Math.max(mark, Math.min(queue.at(-1).end, elapsed))
  }

  function fill() {
    if (closed || !ready || (paused && !wantFrame)) return
    // A seek can yield during fast-forward. Wait for that first reply before
    // pipelining contiguous blocks, which the worker decodes synchronously.
    if (!queue.length && !pending.size) nextRead = mark
    const limit = paused || (!queue.length && mark > 0) ? 1 : depth
    while (queue.length + pending.size < limit && nextRead < total) {
      const id = ++serial
      pending.add(id)
      worker.postMessage({id, start:nextRead})
      nextRead += block
    }
  }

  // A register frame can arrive after onended has retired its audio block.
  // Keep only the worker's independent visual buffers, never the AudioBuffer
  // or source node. A pause can retire blocks before onended runs, too.
  function retire() {
    const {start, end, waves, stride, eg} = queue.shift()
    traces.push({start, end, waves, stride, eg})
    while (traces.length && traces[0].end <= end - traceWindow) traces.shift()
    return end
  }

  function schedule(item) {
    const from = Math.max(mark, item.start)
    if (origin === null || origin + from / rate < context.currentTime) {
      origin = context.currentTime + 0.04 - from / rate
    }
    const source = context.createBufferSource()
    source.buffer = item.buffer
    source.connect(gain)
    item.source = source
    source.onended = () => {
      if (item.source !== source || closed) return
      source.disconnect()
      if (origin !== null && context.currentTime - (origin + item.end / rate) > 0.012)
        depth = maxDepth
      item.done = true
      while (queue[0]?.done) mark = retire()
      if (mark === total) return finish()
      if (!queue.length) {
        origin = null
        depth = maxDepth
        report('Buffering…')
      }
      fill()
    }
    source.start(origin + from / rate, (from - item.start) / rate)
  }

  function playing() {
    report('')
    starting?.resolve()
    starting = null
    audio.onplaying?.()
  }

  function unschedule() {
    origin = null
    for (const item of queue) {
      if (!item.source) continue
      item.source.onended = null
      item.source.stop()
      item.source.disconnect()
      item.source = null
      item.done = false
    }
  }

  function finish() {
    mark = total
    paused = true
    clearInterval(timer)
    report('')
    starting?.resolve()
    starting = null
    audio.ontimeupdate?.()
    audio.onpause?.()
    audio.onended?.()
  }

  function fail(error) {
    if (closed) return
    starting?.reject(error)
    starting = null
    audio.close()
    audio.onerror?.(error)
  }

  function setGain() {
    gain.gain.value = muted ? 0 : volume
  }

  // Match both traces to the audible buffer, not the prefetched chip state.
  function frameAt(sample, envelope) {
    // The panel reads floor(currentTime * rate). Avoid dropping the very
    // first frame after a seek when that round trip loses a single sample.
    if (sample === mark-1 && Math.floor(mark/rate*rate) === sample && !traces.length) sample = mark
    const covers = b => sample >= b.start && sample < b.end
    const item = queue.find(covers) || traces.find(covers)
    if (!item) {
      // A missing historical column must never initiate another decode.
      if (!closed && !queue.length && !wantFrame && sample === mark && mark < total) {
        wantFrame = true
        fill()
      }
      return null
    }
    const data = envelope ? item.eg : item.waves
    if (!item.stride || !data) return null
    const stride = envelope ? item.stride / scopeWidth * 2 : item.stride
    const offset = Math.floor((sample-item.start)/scopeStep)*stride
    return data.subarray(offset,offset+stride)
  }

  const audio = {
    onended, onerror,
    scopeAt(sample) { return frameAt(sample, false) },
    envelopeAt(sample) { return frameAt(sample, true) },
    get paused() { return paused },
    get duration() { return total / rate },
    get currentTime() { return position() / rate },
    set currentTime(seconds) {
      if (closed || !Number.isFinite(seconds)) return
      const target = Math.max(0, Math.min(total, Math.round(seconds * rate)))
      unschedule()
      mark = target
      pending.clear()
      queue.length = 0
      traces.length = 0
      wantFrame = false
      if (!paused && mark === total) return finish()
      if (!paused) report('Seeking…')
      audio.ontimeupdate?.()
      fill()
    },
    get muted() { return muted },
    set muted(value) { muted = Boolean(value); setGain() },
    // Original scope lane numbers, independent of visual chip/channel order.
    setChannelMask(lo, hi) {
      lo >>>= 0
      hi >>>= 0
      if (closed || (lo === maskLo && hi === maskHi)) return
      maskLo = lo
      maskHi = hi
      worker.postMessage({mask: [lo, hi]})
    },
    get volume() { return volume },
    set volume(value) {
      if (Number.isFinite(value)) volume = Math.max(0, Math.min(1, value))
      setGain()
    },
    async play() {
      if (closed) throw new Error('Player is closed')
      if (!paused) return starting?.promise
      if (context.state !== 'running') {
        let timeout
        try {
          await Promise.race([context.resume(), new Promise((_,reject)=>{
            timeout=setTimeout(()=>reject(new DOMException('Audio output is suspended', 'NotAllowedError')),3500)
          })])
          if (context.state!=='running') throw new Error('Audio output is suspended')
        } catch (e) {
          if (closed || e.name==='AbortError') throw new DOMException('Player closed', 'AbortError')
          // Keep device activation errors distinct from decoder failures.
          throw new DOMException(e.message || 'Audio output is suspended', 'NotAllowedError')
        } finally { clearTimeout(timeout) }
      }
      if (closed) throw new DOMException('Player closed', 'AbortError')
      if (!paused) return starting?.promise
      if (mark === total) {
        mark = 0
        traces.length = 0
      }
      paused = false
      starting = {}
      starting.promise = new Promise((resolve,reject)=>Object.assign(starting,{resolve,reject}))
      const started = starting.promise
      timer = setInterval(() => audio.ontimeupdate?.(), 200)
      audio.onplay?.()
      if (queue.length) {
        for (const item of queue) schedule(item)
        playing()
      } else {
        report(ready ? 'Buffering…' : 'Loading player…')
      }
      fill()
      return started
    },
    pause() {
      if (paused || closed) return
      mark = position()
      paused = true
      clearInterval(timer)
      unschedule()
      while (queue.length && queue[0].end <= mark) retire()
      starting?.reject(new DOMException('Playback paused', 'AbortError'))
      starting = null
      report('')
      audio.onpause?.()
    },
    close() {
      if (closed) return
      mark = position()
      closed = paused = true
      clearInterval(timer)
      clearTimeout(initTimer)
      worker.terminate()
      unschedule()
      queue.length = 0
      traces.length = 0
      gain.disconnect()
      starting?.reject(new DOMException('Player closed', 'AbortError'))
      starting = null
      report('')
    }
  }

  worker.onerror = () => fail(new Error('Could not load the libvgm decoder'))
  worker.onmessage = ({data}) => {
    if (closed) return
    if (data.error) return fail(new Error(data.error))
    if (data.total) {
      clearTimeout(initTimer)
      total = data.total
      ready = true
      mark = Math.min(mark, total)
      if (!paused && mark === total) return finish()
      fill()
      return
    }
    if (!pending.delete(data.id)) return
    try {
      const {start,left,right,waves,stride,eg} = data
      const buffer = context.createBuffer(2, left.length, rate)
      buffer.copyToChannel(left, 0)
      buffer.copyToChannel(right, 1)
      const item = {start,end:start+left.length,buffer,waves,stride,eg}
      queue.push(item)
      if (!pending.size) nextRead = item.end
      wantFrame=false
      // The register worker drives ordinary repaints. Prefetching the next
      // block (including one in flight at pause) changes no visible frame.
      const now = position()
      if (start <= now && now < item.end) audio.onscope?.()
      if (!paused) {
        schedule(item)
        if (queue.length === 1) playing()
        fill()
      }
    } catch (e) {
      fail(e)
    }
  }
  worker.postMessage({bytes})
  return audio
}
