// AudioContext can be suspended even when a native media element works.
// Only create this player after Web Audio startup has failed.
const rate = 44100
const header = 44
const frameBytes = 4

function frameCount(bytes) {
  if (!(bytes instanceof Uint8Array) || bytes.length < 64 || bytes.length > 32 * 1024 ** 2)
    throw new Error('Invalid VGM length')
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length)
  const u32 = offset => view.getUint32(offset, true)
  if (u32(0) !== 0x206d6756) throw new Error('Invalid VGM file')
  const first = u32(0x18), loop = u32(0x1c) ? u32(0x20) : 0
  if (!first || loop > first) throw new Error('Invalid VGM duration')
  if (header + (first + loop) * frameBytes > 96 * 1024 ** 2)
    throw new Error('This track exceeds the 96 MiB audio fallback limit.')
  return first + loop
}

function wave(frames) {
  const pcm = frames * frameBytes
  const bytes = new Uint8Array(header + pcm)
  const view = new DataView(bytes.buffer)
  const u32 = (offset, value) => view.setUint32(offset, value, true)
  const u16 = (offset, value) => view.setUint16(offset, value, true)
  u32(0, 0x46464952) // RIFF
  u32(4, bytes.length - 8)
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

async function decode(bytes) {
  const frames = frameCount(bytes)
  const {default: createLibVgm} = await import('./libvgm.js?v=nrt-pce1')
  const lib = await createLibVgm(import.meta.url.startsWith('file:') ? {} : {
    locateFile: file => new URL(file+'?v=nrt-pce1', import.meta.url).href
  })
  const input = lib._malloc(bytes.length)
  if (!input) throw new Error('Not enough memory to decode this track.')
  try {
    lib.HEAPU8.set(bytes, input)
    // Two passes repeat the loop only. The intro is played once.
    if (lib._song_open(input, bytes.length, 2) !== frames)
      throw new Error('The decoder reported an unexpected track length.')
    const wav = wave(frames)
    let next = 0
    for (let i = 0; i < frames;) {
      const count = Math.min(735, frames - i)
      const n = lib._song_render(count)
      if (!(n > 0 && n <= count)) throw new Error('Unexpected end of audio.')
      // A sample upload may replace the heap view. WASM PCM is little-endian.
      const p = lib._song_pcm(), heap = lib.HEAPU8
      if (p < 0 || p + n * frameBytes > heap.length) throw new Error('Invalid PCM buffer.')
      wav.set(heap.subarray(p, p + n * frameBytes), header + i * frameBytes)
      i += n
      if (i >= next && i < frames) {
        self.postMessage({progress: Math.floor(100 * i / frames)})
        next = i + Math.ceil(frames / 40)
      }
    }
    return new Blob([wav], {type:'audio/wav'})
  } finally {
    lib._song_close()
    lib._free(input)
  }
}

// A dedicated, single-use module worker keeps the WASM heap and render
// buffer off the UI thread. Only an immutable Blob crosses back.
if (typeof WorkerGlobalScope !== 'undefined' && self instanceof WorkerGlobalScope) {
  self.onmessage = async ({data}) => {
    self.onmessage = null
    try { self.postMessage({blob: await decode(data)}) }
    catch (e) { self.postMessage({error: e.message || 'Could not decode this track.'}) }
  }
}

export function createElementPlayer(bytes, {onerror, onstatus} = {}) {
  const frames = frameCount(bytes), duration = frames / rate
  let worker, timer, element, url, pending, closed = false
  let mark = 0, muted = false, volume = 1

  function stopWorker() {
    clearTimeout(timer)
    worker?.terminate()
    worker = null
  }
  function detach() {
    stopWorker()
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
      if (pending !== attempt) return
      clearTimeout(timer)
      pending = null
      attempt.resolve()
      onstatus?.('')
    }, error => {
      if (pending !== attempt) return
      clearTimeout(timer)
      if (error.name !== 'NotAllowedError') return fail(error)
      pending = null
      attempt.reject(error)
      onstatus?.('Press Play again to allow audio.')
    })
  }
  function attach(blob) {
    if (!(blob instanceof Blob) || blob.size !== header + frames * frameBytes || blob.type !== 'audio/wav')
      throw new Error('Invalid audio fallback output.')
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
      try { attach(data?.blob) } catch (e) { fail(e) }
    }
    watch()
    // Never detach the verified VGM owned by the archive player.
    const copy = new Uint8Array(bytes)
    job.postMessage(copy, [copy.buffer])
    onstatus?.('Preparing audio…')
  }
  const player = {
    onplay:null, onpause:null, onplaying:null, ontimeupdate:null, onended:null, onerror:null,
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
