import createLibVgm from './libvgm.js?v=op4-bd6de92db206'
import {configureScopes,scopeStep,scopeWidth} from '../chip-layout.js?v=keys-1'

// libvgm borrows the input for the life of this track's worker. Only the
// requested pair of 60 Hz scope frames and matching PCM leave the worker.
const block = scopeStep * 2
let lib, input, size, total, cursor, request, stride
let mask = [0, 0]

function applyMask() {
  if (lib._scope_mute) lib._scope_mute(...mask)
  else if (mask[0] || mask[1]) throw new Error('This decoder lacks channel controls')
}

function rewind() {
  cursor = 0
  // libvgm follows the VGM loop offset without resetting the chip or intro.
  total = lib._song_open(input, size, 2)
  if (total <= 0) throw new Error('Could not open the VGM stream')
  stride=configureScopes(lib,lib.HEAPU8.subarray(input,input+size))
  applyMask()
}

function render(count) {
  const n = lib._song_render(Math.min(4096, count))
  if (n <= 0 || n > count) throw new Error('Unexpected end of audio')
  cursor += n
  return n
}

async function read(id, start) {
  request = id
  // Render from the same chip and resampler boundary used in linear playback.
  // schedule() skips the prefix up to the exact requested sample.
  start -= start % scopeStep
  // Replaying register writes and sample transfers preserves all chip state.
  // Give newer seek requests a chance to interrupt a long fast-forward.
  if (start < cursor) rewind()
  while (cursor < start) {
    const until = performance.now() + 25
    // Preserve the same chip/resampler block boundaries as normal playback.
    do { render(Math.min(start - cursor,scopeStep)) } while (cursor < start && performance.now() < until)
    if (cursor < start) {
      await new Promise(resolve => setTimeout(resolve, 0))
      if (id !== request) return
    }
  }
  const count = Math.min(block, total - start)
  const left = new Float32Array(count)
  const right = new Float32Array(count)
  const frames = Math.ceil(count/scopeStep)
  const waves = new Int8Array(frames*stride)
  const egStride = stride / scopeWidth * 2
  let eg = null
  const pcm = lib._song_pcm() >>> 1
  for (let i = 0; i < count;) {
    if (stride) lib._scope_start()
    const n = render(Math.min(count-i,scopeStep))
    if (stride) {
      const ptr=lib._scope_end()
      const frame = Math.floor(i/scopeStep)
      waves.set(lib.HEAPU8.subarray(ptr,ptr+stride),frame*stride)
      const env = lib._scope_eg?.()
      if (env) {
        // One phase/level pair per scope lane. Copy before the next render.
        eg ??= new Uint8Array(frames*egStride)
        eg.set(lib.HEAPU8.subarray(env,env+egStride),frame*egStride)
      }
    }
    // Sample uploads can replace the WASM heap view during render.
    const samples = lib.HEAP16
    for (let j = 0; j < n; j++, i++) {
      left[i] = samples[pcm + j * 2] / 32768
      right[i] = samples[pcm + j * 2 + 1] / 32768
    }
  }
  const buffers = [left.buffer,right.buffer,waves.buffer]
  if (eg) buffers.push(eg.buffer)
  self.postMessage({id,start,left,right,waves,stride,eg},buffers)
}

self.onmessage = async ({data}) => {
  try {
    if (data.mask) {
      // Masks can arrive while the module loads or a seek yields. They do
      // not replace the pending read request or reset the playback clock.
      mask = data.mask
      if (lib) applyMask()
    } else if (data.bytes) {
      mask = [0, 0]
      lib = await createLibVgm(import.meta.url.startsWith('file:') ? {} : {
        locateFile: file => new URL(file+'?v=op4-bd6de92db206',import.meta.url).href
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
