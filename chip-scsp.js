// The archive's two YMF292 captures use SDIR with software volume envelopes.
// Keep the slot registers independent of live levels and of the post-DSP mix.
import {volumeHistory} from './chip-envelope.js?v=studio-2'
const hex = (n, width = 2) => n.toString(16).toUpperCase().padStart(width, '0')
const word = (r, offset) => (r[offset] << 8) | r[offset + 1]
const octave = r => (((r[16] >> 3) & 15) ^ 8) - 8
const fns = r => word(r, 16) & 1023
const step = r => Math.floor((1024 + fns(r)) * 2 ** (octave(r) + 2))

// TL bits are not an exact linear scale. Quantize at the same Q12 cutoff
// as libvgm's 4x LPANTABLE/RPANTABLE and show the surviving gain in 5 dB bars.
const tlDb = Array.from({length:256}, (_, tl) =>
  (tl >> 2) * 1.5 + (tl & 3) * 0.4)
function level(tl, send, attenuation = 0) {
  if (!send || attenuation === 15) return 0
  const db = tlDb[tl] + (7 - send) * 6 + attenuation * 3
  if (Math.floor(16384 * 10 ** (-db / 20)) === 0) return 0
  return Math.max(1, 19 - Math.round(db / 5))
}

// DIPAN 00 and 10 are both center. Only 0F and 1F completely cut one side.
const tile = n => n === 15 ? 0 : Math.max(1, Math.round(4 * 10 ** (-3 * n / 20)))
const loopName = ['ONCE', 'LOOP', 'REVERSE', 'PING-PONG']

function advance(slot, tick) {
  const elapsed = tick - slot.tick
  slot.tick = tick
  if (!slot.running || elapsed <= 0) return
  const r = slot.r
  slot.position += elapsed * slot.step
  const start = word(r, 4) * 4096, end = word(r, 6) * 4096
  const loop = (r[1] >> 5) & 3
  // SCSP_UpdateSlot also tests the next interpolation address. The N64
  // writer reserves an extra sample at LEA for one-shots.
  if (!loop && slot.position + 4096 >= Math.max(start, end)) {
    slot.running = false
    r[0] &= ~8
  } else if (loop === 1 && end > start && slot.position >= end) {
    slot.position = start + (slot.position - start) % (end - start)
  }
}

export function createScsp(clock) {
  const rate = Math.floor(clock / 512)
  const slots = Array.from({length:32}, (_, i) => ({
    label:String(i + 1).padStart(2, '0'), r:new Uint8Array(32),
    tick:0, position:0, step:4096, running:false, released:true, levels:volumeHistory()
  }))

  function execute(tick) {
    // KYONEX on any one slot commits all 32 KYONB bits together. A held
    // key is not retriggered when a different slot starts.
    for (const slot of slots) {
      advance(slot, tick)
      const r = slot.r
      if (!(r[0] & 8)) {
        slot.released = true
        // SDIR bypasses EG, including release. In these logs the software
        // mutes the sends or writes TL=FF, then reuses the slot on key-on.
        if (!(r[12] & 1)) slot.running = false
      } else if (slot.released) {
        slot.running = true
        slot.released = false
        slot.position = 0
      }
    }
  }

  function write(port, reg, value, sample) {
    if (reg < 0 || reg >= 0x400) return
    const slot = slots[reg >> 5], offset = reg & 31
    const tick = Math.floor(sample * rate / 44100)
    advance(slot, tick)
    const r = slot.r
    r[offset] = value
    if(offset===13 || offset===21 || offset===22) {
      // SCSP SDIR bypasses the envelope generator. Keep even DSP-only
      // sends, and follow programmed attenuation rather than waveform peaks.
      const send=Math.max(r[21]&7,r[22]>>5)
      slot.levels.write(sample,send && r[13]<255?Math.max(0,1-(tlDb[r[13]]+(7-send)*6)/96):0)
    }
    if (offset < 2 && (r[0] & 16)) {
      execute(tick)
      r[0] &= ~16
    } else if (offset === 16 || offset === 17) slot.step = step(r)
  }

  function read(sample) {
    const tick = Math.floor(sample * rate / 44100)
    return slots.map(slot => {
      advance(slot, tick)
      const r = slot.r
      const sa = ((r[1] & 15) << 16) | word(r, 2)
      const lsa = word(r, 4), lea = word(r, 6), loop = (r[1] >> 5) & 3
      const source = (word(r, 0) >> 7) & 3
      const format = ['PCM' + (r[1] & 16 ? '8' : '16'), 'NOISE', 'ZERO', 'OFF'][source]
      const tl = r[13], pan = r[22] & 31, disdl = r[22] >> 5
      const imxl = r[21] & 7, isel = (r[21] >> 3) & 15
      const l = pan < 16 ? pan : 0, rAtt = pan < 16 ? 0 : pan & 15
      const enabled = slot.running && source < 2
      // DSP input is mono. Its final stereo image depends on the program
      // and EFREG outputs, not the direct send's DIPAN.
      const dsp = enabled ? level(tl, imxl) : 0
      const left = !enabled ? 0 : disdl ? level(tl, disdl, l) : dsp
      const right = !enabled ? 0 : disdl ? level(tl, disdl, rAtt) : dsp
      const playing = !!(left || right || dsp)
      const hz = rate * slot.step / 4096
      // Same sample-speed convention as the other PCM panels.
      const key = playing && !source && hz > 0
        ? Math.max(0, Math.min(95, Math.ceil(12 * Math.log2(hz / 4000)) - 1)) : -1
      const freq = hex(word(r, 16), 4)
      const route = disdl ? (imxl ? 'DIR+DSP' : 'DIRECT') : imxl ? 'DSP' : 'OFF'
      const rates=word(r,8), release=word(r,10)
      const sl=(release>>5)&31
      return {
        label:slot.label, key, playing, keyOn:!!(r[0] & 8), left, right,
        panType:'steps', pan, panLeft:tile(l), panRight:tile(rAtt),
        freq, tl, disdl, imxl, isel, dsp, addresses:[sa, lsa, lea],
        ...(r[12]&1 ? {history:slot.levels.read(sample)} : {
          envelope:{ops:[{tl,maxTl:255,ar:rates&31,dr:(rates>>6)&31,d2r:rates>>11,
            rr:release&31,maxRr:31,sl:sl*15/31,knee:sl/31}]}
        }),
        detail:`${route} TL${hex(tl)} P${hex(pan)}`,
        params:[
          `${format}  SA ${hex(sa,5)}  LSA ${hex(lsa,4)}  LEA ${hex(lea,4)}  ${loopName[loop]}`,
          `OCT ${octave(r)}  FNS ${hex(fns(r),3)}  ${Math.round(hz)} HZ  KYONB ${(r[0] >> 3) & 1}  SDIR ${r[12] & 1}`,
          `DIRECT DISDL ${disdl} DIPAN ${hex(pan)}  DSP ISEL ${hex(isel,1)} IMXL ${imxl}`,
          `TL ${hex(tl)}  EFSDL ${r[23] >> 5}  EFPAN ${hex(r[23] & 31)}  LFO ${hex(word(r,18),4)}`
        ]
      }
    })
  }
  return {write, read}
}
