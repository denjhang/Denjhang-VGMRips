// AudioContext can be suspended even when a native media element works.
// Only create this player after Web Audio startup has failed.
const rate = 44100
const header = 44
const frameBytes = 4
const maxWaveMiB = 128
const traceLimit = 24 * 1024 ** 2

function frameCount(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.length < 64 || bytes.length > 32 * 1024 ** 2)
    throw new Error('Invalid VGM length')
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length)
  const u32 = offset => view.getUint32(offset, true)
  if (u32(0) !== 0x206d6756) throw new Error('Invalid VGM file')
  const first = u32(0x18), loop = u32(0x1c) ? u32(0x20) : 0
  if (!first || loop > first) throw new Error('Invalid VGM duration')
  if (header + (first + loop) * frameBytes > maxWaveMiB * 1024 ** 2)
    throw new Error(`This track exceeds the ${maxWaveMiB} MiB audio fallback limit.`)
  return first + loop
}

function waveHeader(frames) {
  const pcm = frames * frameBytes
  const bytes = new Uint8Array(header)
  const view = new DataView(bytes.buffer)
  const u32 = (offset, value) => view.setUint32(offset, value, true)
  const u16 = (offset, value) => view.setUint16(offset, value, true)
  u32(0, 0x46464952) // RIFF
  u32(4, header + pcm - 8)
  u32(8, 0x45564157) // WAVE
  u32(12, 0x20746d66) // fmt
  u32(16, 16)
  u16(20, 1)
  u16(22, 2)
  u32(24, rate)
  u32(28, rate * frameBytes)
  u16(32, frameBytes)
  u16(34, 16)
  u32(36, 0x61746164) // data
  u32(40, pcm)
  return bytes
}

async function decode(bytes, mask) {
  const frames = frameCount(bytes)
  const {default: createLibVgm} = await import('./libvgm.js?v=op4-bd6de92db206')
  // The source tree groups site modules under web/. Pages serves them at its root.
  const {configureScopes,scopeStep,scopeWidth} = await (
    import.meta.url.startsWith('file:') && import.meta.url.includes('/scripts/archive/wasm/')
      ? import('../web/chip-layout.js?v=keys-1')
      : import('../chip-layout.js?v=keys-1'))
  const lib = await createLibVgm(import.meta.url.startsWith('file:') ? {} : {
    locateFile: file => new URL(file+'?v=op4-bd6de92db206', import.meta.url).href
  })
  const input = lib._malloc(bytes.length)
  if (!input) throw new Error('Not enough memory to decode this track.')
  try {
    lib.HEAPU8.set(bytes, input)
    // Two passes repeat the loop only. The intro is played once.
    if (lib._song_open(input, bytes.length, 2) !== frames)
      throw new Error('The decoder reported an unexpected track length.')
    const stride = configureScopes(lib, bytes)
    if (lib._scope_mute) lib._scope_mute(...mask)
    else if (mask[0] || mask[1]) throw new Error('This decoder lacks channel controls')
    // Bound display storage independently of the WAV. Long, many-channel tracks
    // keep fewer snapshots, with exactly the same PCM and seek granularity.
    const egStride = lib._scope_eg ? stride / scopeWidth * 2 : 0
    const maxSnapshots = Math.floor(traceLimit / Math.max(1, stride + egStride))
    const skip = Math.ceil(Math.ceil(frames / scopeStep) / maxSnapshots)
    const interval = skip * scopeStep
    const count = Math.ceil(frames / interval)
    const waves = new Int8Array(count * stride), eg = new Uint8Array(count * egStride)
    // The Blob snapshots each completed part. Reuse a small PCM buffer so
    // long tracks do not require a second full-length copy of the WAV.
    const parts = [waveHeader(frames)]
    const partFrames = scopeStep * 256
    const part = new Uint8Array(Math.min(frames, partFrames) * frameBytes)
    let next = 0
    for (let i = 0; i < frames;) {
      const count = Math.min(scopeStep - i % scopeStep, frames - i)
      const capture = stride && i % interval === 0
      if (capture) lib._scope_start()
      const n = lib._song_render(count)
      if (!(n > 0 && n <= count)) throw new Error('Unexpected end of audio.')
      if (capture) {
        const index = i / interval
        const ptr = lib._scope_end()
        waves.set(lib.HEAPU8.subarray(ptr, ptr + stride), index * stride)
        if (egStride) {
          const env = lib._scope_eg()
          eg.set(lib.HEAPU8.subarray(env, env + egStride), index * egStride)
        }
      }
      // A sample upload may replace the heap view. WASM PCM is little-endian.
      const p = lib._song_pcm(), heap = lib.HEAPU8
      if (p < 0 || p + n * frameBytes > heap.length) throw new Error('Invalid PCM buffer.')
      const offset = i % partFrames
      part.set(heap.subarray(p, p + n * frameBytes), offset * frameBytes)
      i += n
      if (offset + n === partFrames || i === frames)
        parts.push(new Blob([part.subarray(0, (offset + n) * frameBytes)]))
      if (i >= next && i < frames) {
        self.postMessage({progress: Math.floor(100 * i / frames)})
        next = i + Math.ceil(frames / 40)
      }
    }
    return {blob:new Blob(parts, {type:'audio/wav'}), waves, eg, stride, egStride, interval}
  } finally {
    lib._song_close()
    lib._free(input)
  }
}

// A dedicated, single-use module worker keeps the WASM heap and render
// buffer off the UI thread. Transfer the trace buffers without copying them.
if (typeof WorkerGlobalScope !== 'undefined' && self instanceof WorkerGlobalScope) {
  self.onmessage = async ({data}) => {
    self.onmessage = null
    try {
      const result = await decode(data.bytes ?? data, data.mask ?? [0,0])
      self.postMessage(result, [result.waves.buffer, result.eg.buffer])
    }
    catch (e) { self.postMessage({error: e.message || 'Could not decode this track.'}) }
  }
}

export function createElementPlayer(bytes, {onerror, onstatus, mask = [0,0]} = {}) {
  const frames = frameCount(bytes), duration = frames / rate
  let worker, timer, element, url, pending, closed = false
  let mark = 0, muted = false, volume = 1
  let maskLo = mask[0] >>> 0, maskHi = mask[1] >>> 0, trace = null

  function frameAt(sample, envelope) {
    if (!trace || !Number.isFinite(sample) || sample < 0 || sample >= frames) return null
    const stride = envelope ? trace.egStride : trace.stride
    if (!stride) return null
    const data = envelope ? trace.eg : trace.waves
    const first = Math.floor(sample / trace.interval) * stride
    return data.subarray(first, first + stride)
  }

  function stopWorker() {
    clearTimeout(timer)
    worker?.terminate()
    worker = null
  }
  function detach() {
    stopWorker()
    trace = null
    const old = element
    element = null
    if (old) {
      old.pause()
      old.removeAttribute('src')
      old.load()
    }
    if (url) URL.revokeObjectURL(url)
    url = null
  }
  function cancel() {
    pending?.reject(new DOMException('Playback cancelled', 'AbortError'))
    pending = null
  }
  function fail(error) {
    if (closed) return
    pending?.reject(error)
    pending = null
    player.close()
    onerror?.(error)
    player.onerror?.(Object.assign(new Event('error'), {error, message:error.message}))
  }
  function start() {
    const attempt = pending
    const output = element
    // An unavailable output device can also leave HTMLMediaElement.play()
    // pending. Don't hold a complete in-memory WAV indefinitely in that case.
    timer = setTimeout(() => {
      if (pending === attempt) fail(new Error('Audio output timed out. Check the device and press Play again.'))
    }, 20000)
    // Call play directly on retries, within the user's activation.
    let result
    try { result = element.play() }
    catch (e) { result = Promise.reject(e) }
    Promise.resolve(result).then(() => {
      if (pending !== attempt || element !== output) return
      clearTimeout(timer)
      pending = null
      attempt.resolve()
      onstatus?.('')
    }, error => {
      if (pending !== attempt || element !== output) return
      clearTimeout(timer)
      if (error.name !== 'NotAllowedError') return fail(error)
      pending = null
      attempt.reject(error)
      onstatus?.('Press Play again to allow audio.')
    })
  }
  function attach({blob, waves, eg, stride, egStride, interval}) {
    if (!(blob instanceof Blob) || blob.size !== header + frames * frameBytes || blob.type !== 'audio/wav')
      throw new Error('Invalid audio fallback output.')
    if (stride) {
      const n = Math.ceil(frames / interval)
      if (!(waves instanceof Int8Array && eg instanceof Uint8Array && interval > 0 &&
            waves.length === n * stride && eg.length === n * egStride &&
            waves.byteLength + eg.byteLength <= traceLimit))
        throw new Error('Invalid channel display data.')
      trace = {waves, eg, stride, egStride, interval}
    }
    const audio = element = new Audio()
    audio.preload = 'auto'
    audio.muted = muted
    audio.volume = volume
    for (const event of ['play','pause','playing','timeupdate']) {
      audio['on'+event] = e => {
        if (element === audio) player['on'+event]?.(e)
      }
    }
    audio.onended = event => {
      if (element !== audio || !audio.ended) return
      mark = duration
      pending?.resolve()
      pending = null
      detach()
      player.onended?.(event)
    }
    audio.onerror = () => {
      if (element === audio) fail(new Error(audio.error?.message || 'The browser could not play the decoded WAV.'))
    }
    url = URL.createObjectURL(blob)
    audio.src = url
    if (mark) audio.currentTime = mark
    start()
    player.onscope?.()
  }
  function prepare() {
    const job = worker = new Worker(import.meta.url, {type:'module'})
    const watch = () => {
      clearTimeout(timer)
      timer = setTimeout(() => {
        if (job === worker) fail(new Error('Audio decoding timed out. Press Play to retry.'))
      }, 60000)
    }
    job.onerror = job.onmessageerror = e => {
      if (job === worker) fail(new Error(e.message || 'Could not start the audio decoder.'))
    }
    job.onmessage = ({data}) => {
      if (job !== worker) return
      if (data?.progress != null) {
        watch()
        onstatus?.('Preparing audio… '+data.progress+'%')
        return
      }
      stopWorker()
      if (data?.error) return fail(new Error(data.error))
      try { attach(data ?? {}) } catch (e) { fail(e) }
    }
    watch()
    // Never detach the verified VGM owned by the archive player.
    const copy = new Uint8Array(bytes)
    job.postMessage({bytes:copy, mask:[maskLo, maskHi]}, [copy.buffer])
    onstatus?.('Preparing audio…')
  }
  const player = {
    onplay:null, onpause:null, onplaying:null, ontimeupdate:null, onended:null, onerror:null, onscope:null,
    scopeAt(sample) { return frameAt(sample, false) },
    envelopeAt(sample) { return frameAt(sample, true) },
    setChannelMask(lo, hi) {
      lo >>>= 0
      hi >>>= 0
      if (closed || (lo === maskLo && hi === maskHi)) return
      maskLo = lo
      maskHi = hi
      if (!worker && !element) return
      // A decoded WAV has a fixed mix. Release it before rebuilding so rapid
      // changes never queue full tracks or hold multiple audio object URLs.
      const resume = !player.paused
      mark = player.currentTime
      detach()
      if (!resume) return
      if (pending) {
        // Keep the original play promise across edits during startup.
        try { prepare() } catch (error) { fail(error) }
      } else {
        player.play().catch(error => {
          if (!closed && error.name === 'NotAllowedError') player.onpause?.(new Event('pause'))
        })
      }
    },
    get duration() { return duration },
    get paused() { return !pending && (!element || element.paused) },
    get currentTime() { return element?.currentTime ?? mark },
    set currentTime(seconds) {
      if (closed || !Number.isFinite(seconds)) return
      mark = Math.max(0, Math.min(duration, seconds))
      if (element) element.currentTime = mark
      else player.ontimeupdate?.(new Event('timeupdate'))
    },
    get volume() { return volume },
    set volume(value) {
      if (!Number.isFinite(value)) return
      volume = Math.max(0, Math.min(1, value))
      if (element) element.volume = volume
    },
    get muted() { return muted },
    set muted(value) {
      muted = Boolean(value)
      if (element) element.muted = muted
    },
    play() {
      if (closed) return Promise.reject(new DOMException('Player closed', 'AbortError'))
      if (pending) return pending.promise
      if (element && !element.paused) return Promise.resolve()
      const request = pending = {}
      request.promise = new Promise((resolve,reject) => Object.assign(request, {resolve,reject}))
      try {
        if (player.currentTime >= duration) player.currentTime = 0
        if (pending === request) {
          if (element) start()
          else prepare()
        }
      } catch (e) { fail(e) }
      return request.promise
    },
    pause() {
      if (closed || player.paused) return
      cancel()
      stopWorker()
      if (element) element.pause()
      else player.onpause?.(new Event('pause'))
      onstatus?.('')
    },
    close() {
      if (closed) return
      closed = true
      mark = player.currentTime
      cancel()
      detach()
      bytes = null
    }
  }
  return player
}
