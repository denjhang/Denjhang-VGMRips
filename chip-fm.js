// Register monitor. The keyboard follows chip pitch. Meters are MDPlayer-style
// key-on peaks and level registers, not measurements of the mixed PCM output.
import {volumeHistory} from './chip-envelope.js?v=studio-2'
const RATE = 44100
const clocks = {YM2612:7670454, YM2203:3993600, YM2608:7987200, YM2151:3579545, 'AY-3-8910':1789773}
const drums = ['BD', 'SD', 'TOP', 'HH', 'TOM', 'RIM']
const drumSizes = [448, 640, 5952, 384, 640, 128]
const slots = [0, 2, 1, 3] // register order is OP1, OP3, OP2, OP4
const carriers = [8, 8, 8, 8, 10, 14, 14, 15] // bits in logical OP1..4 order
const hex = (value, width=2) => value.toString(16).toUpperCase().padStart(width, '0')
const bits = value => value.toString(2).padStart(4, '0')
const key = n => Math.min(95, Math.max(0, Math.round(n)))
const pitch = hz => hz > 0 ? key(45 + 12 * Math.log2(hz / 440)) : -1
const word = (regs, addr) => regs[addr] | regs[addr+1] << 8
const peak = (now, start) => Math.max(0, 1536 - 50 * Math.floor((now - start) * 60 / RATE))

function row(label, note, volume, pan, freq, detail, params) {
  const level = Math.max(0, Math.min(19, Math.floor(volume)))
  const mono = pan === null
  return {
    label, key:note, pan:mono ? 3 : pan, panType:mono ? 'none' : 'binary',
    left:mono || pan & 2 ? level : 0, right:mono || pan & 1 ? level : 0,
    freq, detail, params
  }
}

// The AY envelope has 16 steps. Yamaha SSGs use 32 steps in the same time.
// Integrate at period/clock changes so repeated reads never advance time.
function createSsg(regs, yamaha, getClock, standalone) {
  const steps = yamaha ? 32 : 16
  const history = Array.from({length:3},()=>volumeHistory())
  let start = 0, phase = 0
  function position(now) {
    const period = word(regs, 11)
    const ticks = Math.max(8, period * (yamaha ? 8 : 16))
    return phase + (now - start) * getClock() / (ticks * RATE)
  }
  function change(now, reset) {
    phase = reset ? 0 : position(now)
    start = now
  }
  function read(now) {
    const shape = regs[13] & 15
    const step = position(now), count = Math.floor(step)
    const cycle = Math.floor(count / steps)
    const attack = !!(shape & 4)
    let env
    if (cycle && !(shape & 8)) env = 0
    else if (cycle && (shape & 1)) env = attack !== !!(shape & 2) ? steps-1 : 0
    else {
      const up = attack !== !!((shape & 2) && (cycle & 1))
      env = up ? count % steps : steps-1 - count % steps
    }
    const noise = regs[6] & 31
    return [0,1,2].map(i => {
      const toneOn = !(regs[7] & 1 << i), noiseOn = !(regs[7] & 8 << i)
      const mix = (toneOn ? 'T' : '-') + (noiseOn ? 'N' : '-')
      const vol = regs[8+i] & 31, useEnv = !!(vol & 16)
      const level = useEnv ? env / (steps-1) : vol / 15
      const period = word(regs, i*2) & 4095
      const hz = getClock() / (16 * Math.max(1, period))
      const note = toneOn && vol ? pitch(hz) : -1
      const result = row((standalone ? 'AY' : 'SSG') + (i+1), note, toneOn || noiseOn ? level*19 : 0,
        null, hex(period,3), mix+' V'+hex(vol)+' N'+hex(noise), [
          'TONE '+hex(period,3)+' '+hz.toFixed(1)+'Hz MIX '+hex(regs[7])+' NOISE '+hex(noise),
          'VOL '+hex(vol)+' ENV '+(useEnv ? 'ON' : 'OFF')+' PERIOD '+hex(word(regs,11),4)+
            ' SHAPE '+hex(shape,1)+' STEP '+env
        ])
      if(useEnv) result.envelope={type:'ssg',shape,position:step/steps,level}
      else result.history=history[i].read(now)
      return result
    })
  }
  return {change, read, history}
}

// YM2608 Delta-T plays two nibbles per byte. Keep the consumed nibble count
// across delta-N changes so an unrepeated sample can expire without a stop.
function createAdpcm(regs, clock) {
  const history=volumeHistory()
  let active = false, origin = 0, consumed = 0
  const delta = () => word(regs, 9)
  const speed = () => clock * delta() / (144 * 65536)
  const position = now => consumed + (now - origin) * speed() / RATE
  function write(reg, value, now) {
    if (reg === 0) {
      active = (value & 0xc1) === 0x80
      origin = now
      consumed = 0
    } else if (reg === 9 || reg === 10) {
      consumed = position(now)
      origin = now
    }
  }
  function read(now) {
    const ctl = regs[0], pan = regs[1] >> 6, volume = regs[11]
    const unit = regs[1] & 3 ? 32 : 4
    const start = word(regs, 2) * unit, end = (word(regs, 4) + 1) * unit
    const repeat = !!(ctl & 16), external = !!(ctl & 32)
    const length = ((end - start + unit*65536) % (unit*65536) || unit*65536) * 2
    const playing = active && delta() && (repeat || !external || position(now) < length)
    const note = playing && pan ? key(36 + 12 * Math.log2(speed() / (9447*7987200/(144*65536)))) : -1
    const result=row('ADPCM', note, playing ? 19*volume/255 : 0, pan, hex(delta(),4),
      'D'+hex(delta(),4)+' V'+hex(volume)+(repeat ? ' LOOP' : ''), [
        'CTRL '+hex(ctl)+' MODE '+hex(regs[1])+' '+(external ? 'MEM' : 'CPU')+
          ' DELTA-N '+hex(delta(),4)+' '+speed().toFixed(1)+'Hz',
        'START '+hex(start,6)+' END '+hex(end-1,6)+' LIMIT '+hex(word(regs,12)*unit,6),
        'LEVEL '+hex(volume)+' DATA '+hex(regs[8])+' PRESCALE '+hex(word(regs,6)&0x7ff,3)
      ])
    result.history=history.read(now)
    return result
  }
  return {write, read, history}
}

function operator(regs, channel, op, opm, start) {
  const offset = channel + slots[op] * (opm ? 8 : 4)
  const register = i => regs[offset + (opm ? 0x40+i*32 : 0x30+i*16)]
  const dt = register(0), tl = register(1)&127, ar = register(2)
  const dr = register(3), sr = register(4), rr = register(5)
  const values = [ar&31, dr&31, sr&31, rr&15, rr>>4, tl, ar>>6, dt&15, dt>>4&7, dr>>7,
    opm ? sr>>6 : register(6)&15]
  return {
    tl,
    envelope:{tl,ar:ar&31,dr:dr&31,d2r:sr&31,rr:rr&15,sl:rr>>4,start},
    text:'OP'+(op+1)+values.map((v,i) => String(v).padStart(i === 5 ? 4 : 3)).join('')
  }
}

export function createFm(chip, clock, options={}) {
  if (!Object.hasOwn(clocks, chip)) throw new RangeError('Unsupported FM/SSG chip: '+chip)
  clock = clock || clocks[chip]
  const opm = chip === 'YM2151', opna = chip === 'YM2608', opn = chip === 'YM2203'
  const dac = chip === 'YM2612', ay = chip === 'AY-3-8910'
  const banks = [new Uint8Array(256), new Uint8Array(256)]
  const [a, b] = banks
  if (dac || opna) for (const bank of banks) bank.fill(0xc0, 0xb4, 0xb7)
  if (opna) a.fill(0xc0, 0x18, 0x1e)
  const channels = opm ? 8 : opn ? 3 : 6
  const keys = new Uint8Array(channels)
  const hits = new Float64Array(channels * 4).fill(-Infinity)
  const starts = new Float64Array(channels * 4).fill(-1)
  const rhythm = new Float64Array(6).fill(-Infinity)
  const drumVolumes=opna?drums.map(()=>volumeHistory()):[]
  const dacHistory=dac?volumeHistory():null
  let pmd = 0, amd = 0, prescaler = 2
  let dacTime = -Infinity, dacPeak = 0
  const fmRate = () => clock / ((opn ? 12 : 24) * [2,2,6,3][prescaler])
  const yamaha = !ay || !!(options.ayType & 16)
  const ssgRate = () => {
    const divider = ay ? 1 : [1,1,4,2][prescaler] / (opn ? 2 : 1)
    return clock / divider / (yamaha && (options.ayFlags & 16) ? 2 : 1)
  }
  const ssg = ay || opn || opna ? createSsg(a, yamaha, ssgRate, ay) : null
  const adpcm = opna ? createAdpcm(b, clock) : null
  const dacLevel = now => Math.max(0, dacPeak - (now - dacTime) * 190 / RATE)

  function trigger(ch, mask, now) {
    // Repeating a key mask can refresh a meter without restarting the EG.
    const rising = mask & ~keys[ch]
    const changed = ch === 2 && !opm && (a[0x27]&0xc0) ? rising : mask
    for (let i = 0; i < 4; i++) {
      if (rising & 1 << i) starts[ch*4+i] = now
      if (changed & 1 << i) hits[ch*4+i] = now
    }
    keys[ch] = mask
  }

  function write(port, reg, value, sample) {
    if (port && !(opna || dac)) return
    const prescale = (opn || opna) && reg >= 0x2d && reg <= 0x2f
    if (!port && ssg && (prescale || reg >= 11 && reg <= 13)) ssg.change(sample, reg === 13)
    if (port && adpcm && reg <= 13) adpcm.write(reg, value, sample)
    banks[port][reg] = value
    if(!port && ssg && reg>=8 && reg<=10) ssg.history[reg-8].write(sample,(value&16)?0:(value&15)/15)
    if(port && adpcm && reg===11) adpcm.history.write(sample,value/255)
    if(!port && opna && (reg===0x11 || (reg>=0x18 && reg<=0x1d)))
      drumVolumes.forEach((h,i)=>h.write(sample,(a[0x11]&63)*(a[0x18+i]&31)/(63*31)))
    if (port || ay) return
    if (opm) {
      if (reg === 8) trigger(value & 7, value >> 3 & 15, sample)
      if (reg === 0x19) {
        if (value & 128) pmd = value & 127
        else amd = value
      }
    } else if (reg === 0x28 && (value & 3) !== 3) {
      trigger((value & 3) + (!opn && value & 4 ? 3 : 0), value >> 4, sample)
    } else if (prescale) {
      if (reg === 0x2f) prescaler = 0
      else prescaler |= reg === 0x2d ? 2 : 1
    } else if (dac && reg === 0x2a && (a[0x2b] & 128)) {
      dacHistory.write(sample,Math.abs(value-128)/128)
      dacPeak = Math.max(dacLevel(sample), 19 * Math.abs(value - 128) / 127)
      dacTime = sample
    } else if (dac && reg === 0x2b && !(value & 128)) {
      dacPeak = 0
      dacHistory.write(sample,0)
    } else if (opna && reg === 0x10) {
      for (let i = 0; i < 6; i++) if (value & 1 << i) rhythm[i] = value & 128 ? -Infinity : sample
    }
  }

  function fm(ch, now, slot=-1) {
    const regs = banks[!opm && ch >= 3 ? 1 : 0], c = opm ? ch : ch % 3
    const control = regs[(opm ? 0x20 : 0xb0) + c]
    const alg = control & 7, fb = control >> 3 & 7
    const mod = regs[(opm ? 0x38 : 0xb4) + c]
    const pan = opn ? null : opm ? (control >> 5 & 2) | (control >> 7) : mod >> 6
    const ams = opm ? mod & 3 : mod >> 4 & 3
    const pms = opm ? mod >> 4 & 7 : mod & 7
    const mask = keys[ch], split = slot >= 0
    const ops = slots.map((_, i) => operator(regs, c, i, opm, starts[ch*4+i]))
    let level = 0
    const enabled = mask & (split ? 1 << slot : carriers[alg])
    for (let i = 0; i < 4; i++) if (enabled & 1 << i) {
      const amp = peak(now, hits[ch*4+i]) * (127-ops[i].tl) / 127
      level = Math.max(level, amp / 80)
    }
    const label = slot > 0 ? 'EX'+(slot+1) : 'FM0'+(ch+1)
    const params = ['ALG '+alg+' FB '+fb+' AMS '+ams+(opm ? ' PMS ' : ' FMS ')+pms+
      ' SLOT '+bits(mask)+' PAN '+(pan ?? 3)]
    let freq, note
    if (opm) {
      const kc = regs[0x28+c] & 127, kf = regs[0x30+c] >> 2
      freq = hex(kc)+hex(kf)
      // OPM KC has four unused note codes per octave. KC 4A is A4.
      note = key(kc - (kc >> 2) - 11 + kf/64 + 12*Math.log2(clock / 3579545))
      params.push('KC '+hex(kc)+' KF '+hex(kf)+' LFO '+hex(a[0x18])+' WAVE '+(a[0x1b]&3)+
        ' PMD '+hex(pmd)+' AMD '+hex(amd),
        'NOISE '+(a[15]>>7)+' NF '+hex(a[15]&31)+' SYNC '+(a[1]>>1&1)+
        ' TA '+hex((a[16]<<2)|(a[17]&3),3)+' TB '+hex(a[18])+' CTL '+hex(a[20]))
    } else {
      const addr = split ? [0xa9,0xaa,0xa8,0xa2][slot] : 0xa0+c
      const fnum = regs[addr] | (regs[addr+4] & 7) << 8, block = regs[addr+4] >> 3 & 7
      const hz = fmRate() * fnum * 2 ** (block-21)
      freq = hex(block<<11 | fnum,4)
      note = pitch(hz)
      params.push('FNUM '+hex(fnum,3)+' BLK '+block+' '+hz.toFixed(1)+'Hz'+
        (split ? ' CH3 OP'+(slot+1)+' REG '+hex(addr) : ''),
        'LFO '+hex(a[0x22]&15)+' TA '+hex((a[0x24]<<2)|(a[0x25]&3),3)+' TB '+hex(a[0x26])+
        ' MODE '+hex(a[0x27])+' DIV '+[2,2,6,3][prescaler])
    }
    params.push('OP AR DR SR RR SL  TL KS ML DT AM '+(opm ? 'D2' : 'SG'), ...ops.map(o => o.text))
    const detail = freq+' A'+alg+' F'+fb+' S'+hex(mask,1)
    if (dac && ch === 5 && (a[0x2b] & 128)) {
      params.unshift('DAC ENABLE '+hex(a[0x2b])+' DATA '+hex(a[0x2a])+' FM06 OFF')
      const result=row('DAC', -1, dacLevel(now), pan, hex(a[0x2a]), 'DAC '+hex(a[0x2a]), params)
      result.history=dacHistory.read(now)
      return result
    }
    const result=row(label, (split ? enabled : mask) ? note : -1, level, pan, freq, detail, params)
    const outputs=enabled||carriers[alg]
    let preferred=3
    for(let i=0;i<3;i++) if((outputs & 1<<i) &&
      (!(outputs & 1<<preferred) || ops[i].tl<ops[preferred].tl)) preferred=i
    result.envelope={ops:ops.map(op=>op.envelope),preferred,slot:split?slot:null}
    return result
  }

  function read(sample) {
    if (ay) return ssg.read(sample)
    const split = !opm && !!(a[0x27]&0xc0)
    const rows = Array.from({length:channels}, (_,i) => fm(i, sample, split && i===2 ? 0 : -1))
    if (ssg) rows.push(...ssg.read(sample))
    if (!opm) for (let i = 1; i < 4; i++) {
      rows.push(split ? fm(2, sample, i) : row('EX'+(i+1), -1, 0, null, '----', 'CH3 OFF', []))
    }
    if (opna) {
      rows.push(adpcm.read(sample))
      const tl = a[0x11]&63
      drums.forEach((label, i) => {
        const reg = a[0x18+i], il = reg&31
        const length = drumSizes[i] * 2 * (i<4 ? 3 : 6) * RATE / fmRate()
        const volume = sample-rhythm[i] < length ? peak(sample, rhythm[i]) * ((tl*il)>>4) / 127 / 80 : 0
        const result=row(label, -1, volume, reg>>6, hex(il), 'TL'+hex(tl)+' IL'+hex(il),
          ['RHYTHM '+label+' TOTAL '+hex(tl)+' LEVEL '+hex(il)+' REG '+hex(0x18+i)+'='+hex(reg)])
        result.history=drumVolumes[i].read(sample)
        rows.push(result)
      })
    }
    return rows
  }
  return {write, read}
}
