import createLibVgm from './libvgm.js?v=4'
import {configureScopes,scopeStep} from '../chip-layout.js'

// libvgm borrows the input for the life of this track's worker. Only the
// requested half-second of PCM crosses the worker boundary at a time.
const block = 22050
let lib, input, size, total, cursor, request, stride

function rewind() {
  cursor = 0
  // libvgm follows the VGM loop offset without resetting the chip or intro.
  total = lib._song_open(input, size, 2)
  if (total <= 0) throw new Error('Could not open the VGM stream')
  stride=configureScopes(lib,lib.HEAPU8.subarray(input,input+size))
}

function render(count) {
  const n = lib._song_render(Math.min(4096, count))
  if (n <= 0 || n > count) throw new Error('Unexpected end of audio')
  cursor += n
  return n
}

async function read(id, start) {
  request = id
  // Replaying register writes and sample transfers preserves all chip state.
  // Give newer seek requests a chance to interrupt a long fast-forward.
  if (start < cursor) rewind()
  while (cursor < start) {
    const until = performance.now() + 25
    do { render(start - cursor) } while (cursor < start && performance.now() < until)
    if (cursor < start) {
      await new Promise(resolve => setTimeout(resolve, 0))
      if (id !== request) return
    }
  }
  const count = Math.min(block, total - start)
  const left = new Float32Array(count)
  const right = new Float32Array(count)
  const waves = new Int8Array(Math.ceil(count/scopeStep)*stride)
  const pcm = lib._song_pcm() >>> 1
  for (let i = 0; i < count;) {
    if (stride) lib._scope_start()
    const n = render(Math.min(count-i,scopeStep))
    if (stride) {
      const ptr=lib._scope_end()
      waves.set(lib.HEAPU8.subarray(ptr,ptr+stride),Math.floor(i/scopeStep)*stride)
    }
    // Sample uploads can replace the WASM heap view during render.
    const samples = lib.HEAP16
    for (let j = 0; j < n; j++, i++) {
      left[i] = samples[pcm + j * 2] / 32768
      right[i] = samples[pcm + j * 2 + 1] / 32768
    }
  }
  self.postMessage({id,start,left,right,waves,stride},[left.buffer,right.buffer,waves.buffer])
}

self.onmessage = async ({data}) => {
  try {
    if (data.bytes) {
      lib = await createLibVgm(import.meta.url.startsWith('file:') ? {} : {
        locateFile: file => new URL(file+'?v=4',import.meta.url).href
      })
      size = data.bytes.length
      input = lib._malloc(size)
      if (!input) throw new Error('Not enough memory to play this track')
      lib.HEAPU8.set(data.bytes, input)
      rewind()
      self.postMessage({total})
    } else {
      await read(data.id, data.start)
    }
  } catch (e) {
    self.postMessage({error: e.message || 'VGM decoding failed'})
  }
}
