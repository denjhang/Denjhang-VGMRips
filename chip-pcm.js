// Register displays only. Advance from VGM timestamps (44.1 kHz), independently
// of the audio worker's decode buffer. A backward seek replays into a new chip.
import {volumeHistory} from './chip-envelope.js?v=studio-2'
const hex = (value, size = 4) => value.toString(16).toUpperCase().padStart(size, '0')
const label = index => String(index + 1).padStart(2, '0')
const meter = volume => Math.min(19, Math.floor(volume / 11.7))

// MDPlayer frmC352.searchC352Note shows *sample speed*, not the fundamental
// of the instrument in ROM. Use that same 8 kHz reference for YMZ280B.
const ratios = [1, 1.059475575, 1.122467701, 1.189205718, 1.259918966, 1.334836786,
  1.414226741, 1.498318171, 1.587416864, 1.681828606, 1.781820962, 1.887776164]
function speedKey(hz) {
  if (!hz) return -1
  const octave = Math.max(0, Math.min(7, Math.floor(Math.log2(hz / 4000))))
  const ratio = hz / (4000 << octave)
  for (let n = 11; n >= 0; n--) {
    if (ratio > ratios[n]) return octave * 12 + n
  }
  return Math.max(0, octave * 12 - 1)
}

// DrawBuff.drawPanType2P draws each half from an independent 4-by-8 tile.
const tile = nibble => nibble ? 1 + (nibble >> 2) : 0
const panPair = word => (word >> 12) | (word & 0xf0)

const BUSY = 0x8000, ON = 0x4000, OFF = 0x2000, HISTORY = 0x800
const BACKWARD = 0x40, LINK = 0x20, NOISE = 0x10, LOOP = 2, REVERSE = 1

// C352 compares only the low word of the address. Skip whole periods when
// seeking, including for the bidirectional LOOP + REVERSE mode.
function fetchC352(v, count) {
  const r = v.r, flags = r[3], end = r[6], loop = r[7]
  if (!count || (flags & NOISE)) return
  if ((flags & (LOOP | REVERSE)) === (LOOP | REVERSE)) {
    const dir = (flags & BACKWARD) ? -1 : 1
    const distance = (dir < 0 ? v.pos - loop : end - v.pos) & 0xffff
    if (count <= distance) {
      v.pos += dir * count
      return
    }
    v.pos += dir * distance
    count -= distance
    const span = ((end - loop) & 0xffff) || 65536
    count %= span * 2
    if (!count || count > span) {
      v.pos -= dir * (count ? span * 2 - count : 0)
    } else {
      v.pos -= dir * count
      r[3] ^= BACKWARD
    }
    return
  }
  const reverse = flags & REVERSE
  const distance = (reverse ? v.pos - end : end - v.pos) & 0xffff
  v.pos += (reverse ? -1 : 1) * Math.min(count, distance)
  if (count <= distance) return
  if (!(flags & LOOP)) {
    r[3] = (flags | OFF) & ~BUSY
    return
  }
  r[3] |= HISTORY
  count -= distance + 1
  const period = ((end - loop) & 0xffff) + 1
  const bank = flags & LINK ? r[5] : (v.pos >>> 16) + (loop > end ? Math.floor(count / period) : 0)
  v.pos = (bank & 255) * 65536 + loop + count % period
}

function createC352(clock, options) {
  const rate = Math.floor(clock / (4 * (options.divider || 72)))
  const voices = Array.from({length:32}, () => ({
    r:new Uint16Array(8), written:0, pos:0, phase:0, tick:0, levels:volumeHistory()
  }))
  let control = 0

  function advance(v, sample) {
    const tick = Math.floor(sample * rate / 44100)
    const elapsed = tick - v.tick
    v.tick = tick
    if (elapsed <= 0 || !(v.r[3] & BUSY)) return
    const phase = v.phase + elapsed * v.r[2]
    v.phase = phase & 0xffff
    fetchC352(v, Math.floor(phase / 65536))
  }

  function write(port, reg, value, sample) {
    if (reg >= 0 && reg < 256) {
      const v = voices[reg >> 3]
      advance(v, sample)
      v.r[reg & 7] = value
      if((reg & 7)<2) {
        const front=v.r[0], rear=options.muteRear?0:v.r[1]
        v.levels.write(sample,Math.max(front>>8,front&255,rear>>8,rear&255)/255)
      }
      if ((reg & 7) === 3) v.written = value
    } else if (reg === 0x200) {
      control = value
    } else if (reg === 0x202) {
      for (const v of voices) {
        const r = v.r
        if (!(r[3] & (ON | OFF))) continue
        advance(v, sample)
        v.phase = 0xffff
        if (r[3] & ON) {
          v.pos = r[4] * 65536 + r[5]
          r[3] = (r[3] | BUSY) & ~(ON | HISTORY)
        } else {
          r[3] &= ~(BUSY | OFF)
        }
      }
    }
  }

  function read(sample) {
    return voices.map((v, index) => {
      advance(v, sample)
      const [front, rear, step, flags, ...addresses] = v.r
      const playing = !!(flags & BUSY)
      // There is no separate pan register. Hold the programmed front/rear
      // balance even after KEYOFF, while the active volume meters go dark.
      const pan = panPair(front), rearPan = panPair(rear)
      const hz = rate * step / 65536
      // Like frmC352, show programmed levels, not ROM amplitude or DAC ramps.
      const f = playing ? front : 0, b = playing && !options.muteRear ? rear : 0
      return {
        label:label(index), playing, flags, freq:hex(step), addresses,history:v.levels.read(sample),
        key:playing && !(flags & NOISE) ? speedKey(hz) : -1,
        left:meter(f >> 8), right:meter(f & 255), rearLeft:meter(b >> 8), rearRight:meter(b & 255),
        panType:'steps', pan, panLeft:tile(pan & 15), panRight:tile(pan >> 4),
        rearPan, rearPanLeft:tile(rearPan & 15), rearPanRight:tile(rearPan >> 4),
        detail:`F ${hex(front)} R ${hex(rear)}`,
        params:[
          `FREQ ${hex(step)}  FLAGS ${hex(flags)}  WRITE ${hex(v.written)}  CTRL ${hex(control)}`,
          `BANK ${hex(addresses[0])}  START ${hex(addresses[1])}  END ${hex(addresses[2])}  LOOP ${hex(addresses[3])}`,
          `POS ${hex(v.pos & 0xffffff, 6)}  ${Math.round(hz)} HZ  ${flags & NOISE ? 'NOISE' : flags & 8 ? 'MU-LAW' : 'PCM8'}`
        ]
      }
    })
  }
  return {write, read}
}

function createYMZ(clock) {
  const rate = Math.floor(clock / 192)
  let control = 0
  const voices = Array.from({length:8}, () => ({
    addresses:[0,0,0,0], fnum:0, mode:0, raw:0, pan:0, tl:0,
    keyOn:false, loop:false, playing:false, tick:0, phase:0, pos:0, levels:volumeHistory()
  }))
  const units = v => 1 + (v.fnum & (v.mode === 1 ? 255 : 511))

  function advance(v, sample) {
    const tick = Math.floor(sample * rate / 44100)
    const elapsed = tick - v.tick
    v.tick = tick
    if (elapsed <= 0 || !v.playing) return
    // libvgm's native rate is twice the ADPCM maximum. Carry fractional
    // samples across pitch changes, and count positions in nibbles.
    const phase = v.phase + elapsed * units(v)
    v.phase = phase % 512
    const count = Math.floor(phase / 512)
    if (!count) return
    const [, start, end, stop] = v.addresses
    const stride = 1 << (v.mode - 1)
    const until = address => Math.max(1, Math.ceil((address * 2 - v.pos) / stride))
    const firstLoop = v.loop ? until(end) : Infinity
    const last = until(stop)
    // A loop is taken before testing STOP, even when both addresses match.
    if (count >= firstLoop && firstLoop <= last) {
      v.pos = start * 2
      v.playing = start < stop
      if (v.playing) v.pos += ((count - firstLoop) % until(end)) * stride
    } else {
      v.pos += Math.min(last, count) * stride
      if (count >= last) v.playing = false
    }
  }

  function write(port, reg, value, sample) {
    if (reg === 0xff) {
      if ((control ^ value) & 0x80) {
        for (const v of voices) {
          advance(v, sample)
          v.playing = !!(value & 0x80) && v.keyOn && v.loop
        }
      }
      control = value
      return
    }
    if (reg < 0 || reg >= 0x80) return
    const v = voices[(reg >> 2) & 7]
    advance(v, sample)
    const field = reg & 3
    if (reg >= 0x20) {
      const shift = (3 - (reg >> 5)) * 8
      v.addresses[field] = (v.addresses[field] & ~(255 << shift)) | (value << shift)
    } else if (field === 0) {
      v.fnum = (v.fnum & 256) | value
    } else if (field === 1) {
      v.raw = value
      v.fnum = (v.fnum & 255) | ((value & 1) << 8)
      v.loop = !!(value & 16)
      const mode = (value >> 5) & 3
      if (mode) v.mode = mode
      const keyOn = !!mode && !!(value & 128)
      if (!v.keyOn && keyOn && (control & 128)) {
        v.playing = true
        v.pos = v.addresses[0] * 2
        v.phase = 0
      }
      if (!keyOn) v.playing = false
      v.keyOn = keyOn
    } else if (field === 2) {
      v.tl = value
      v.levels.write(sample,value/255)
    }
    else v.pan = value & 15
  }

  function read(sample) {
    return voices.map((v, index) => {
      advance(v, sample)
      const {pan, tl, fnum, loop, playing} = v
      // The four MDPlayer lamps are register bits, not effective playback
      // state: mode 0 cancels a trigger and STOP does not clear the key bit.
      const keyOn = !!(v.raw & 128), mode = (v.raw >> 5) & 3
      const l = Math.min(7, 15 - pan), r = Math.max(0, Math.min(7, pan - 1))
      const hz = clock * units(v) / (384 * 256)
      const [start, ls, le, stop] = v.addresses.map(a => hex(a, 6))
      return {
        label:label(index), key:playing ? speedKey(hz) : -1,
        playing, keyOn, mode, loop, freq:hex(fnum, 3), tl, addresses:[...v.addresses],
        history:v.levels.read(sample),
        left:playing ? meter(Math.floor(tl * l / 7)) : 0,
        right:playing ? meter(Math.floor(tl * r / 7)) : 0,
        panType:'steps', pan, panLeft:tile(Math.floor(l * 15 / 7)), panRight:tile(Math.floor(r * 15 / 7)),
        detail:`${['OFF','ADPCM','PCM8','PCM16'][mode]} ${playing ? 'ON' : 'OFF'}${loop ? ' LOOP' : ''}`,
        params:[
          `FNUM ${hex(fnum,3)}  TL ${hex(tl,2)}  PAN ${hex(pan,1)}  KEY ${hex(v.raw,2)}  CTRL ${hex(control,2)}`,
          `START ${start}  LOOP ${ls}-${le}  STOP ${stop}`,
          `POS ${hex(v.pos >> 1,6)}  ${Math.round(hz)} HZ`
        ]
      }
    })
  }
  return {write, read}
}

function createPWM(clock) {
  const levels=volumeHistory(), instantaneous=[0,0]
  let ctrl = 0, cycle = 0, midpoint = 2048, offset = midpoint, calibrated = false
  const data = [0, 0], peakUntil = [0, 0]
  // PWM is a stereo DAC, with no note register. A linear peak envelope keeps
  // fast changes visible and expires on the VGM clock even if writes stop.
  const decay = 44100 * 0.12
  function pulse(side, value, sample) {
    if (data[side] === value) return
    data[side] = value
    const signed = value & 0x800 ? value - 4096 : value
    const level = value ? Math.min(1, Math.abs(signed - offset) / midpoint) : 0
    instantaneous[side]=level
    levels.write(sample,Math.max(...instantaneous))
    peakUntil[side] = Math.max(peakUntil[side], sample + level * decay)
  }
  function write(port, reg, value, sample) {
    value &= 4095
    if (reg === 0) ctrl = value
    if (reg === 1) {
      cycle = value
      offset = midpoint = (((cycle - 1) & 4095) >> 1) + 1
    }
    // libvgm pwm.c uses the first mono/equal pair as the DC offset.
    if (!calibrated && (reg === 4 || (reg === 3 && data[0] === value))) {
      offset = value
      calibrated = true
    }
    if (reg === 2 || reg === 4) pulse(0, value, sample)
    if (reg === 3 || reg === 4) pulse(1, value, sample)
  }
  function read(sample) {
    const [left, right] = peakUntil.map(end => Math.max(0, Math.round((end - sample) * 19 / decay)))
    return [{
      label:'01', key:-1, left, right, pan:0, panType:'none',history:levels.read(sample),
      detail:`L ${hex(data[0],3)} R ${hex(data[1],3)}`,
      params:[`CTRL ${hex(ctrl,3)}  CYCLE ${hex(cycle,3)}  OFFSET ${hex(offset,3)}  CLOCK ${clock} HZ`]
    }]
  }
  return {write, read}
}

export function createPcm(chip, clock, options = {}) {
  switch (chip.toUpperCase()) {
    case 'C352': return createC352(clock, options)
    case 'YMZ280B': return createYMZ(clock)
    case 'PWM':
    case '32X PWM': return createPWM(clock)
    default: throw new RangeError(`Unknown PCM chip: ${chip}`)
  }
}
