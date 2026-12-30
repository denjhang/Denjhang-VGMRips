"""Fractional YMZ280B pitch using timed FNUM changes on a sustained voice."""

import math

from gba_sappy import FPS, ticks


def interpolate(data, end, clock, tolerance=12):
    """Refine large pitch steps while retaining the original key-on and wave.

    An MP2K rate holds until the next change on its own voice. Share this
    interval between adjacent FNUM values. Distribute the rounded number
    of upper steps across blocks of at most 32 VGM ticks, carrying the
    fractional remainder forward so the cumulative cursor stays close.
    """
    events = data["pcm"]
    unit = clock / (384 * 256)
    units_per_step = data["rate"] / ((1 << 23) * unit)
    refined = []
    next_tick = {}
    error = 0
    for frame, channel, address, step, left, right in reversed(events):
        if frame >= end:
            continue
        start = ticks(frame)
        length = next_tick.get(channel, ticks(end)) - start
        next_tick[channel] = start
        if not address:
            refined.append((frame, channel, address, step, left, right))
            continue
        rate = step * units_per_step
        if not 1 <= rate <= 512 or length < 1:
            raise ValueError("Pitch interpolation outside the YMZ280B range")
        cents = abs(1200 * math.log2(round(rate) / rate))
        if cents <= tolerance:
            refined.append((frame, channel, address, step, left, right))
            continue
        lower = math.floor(rate)
        fraction = rate - lower
        count = round(length * fraction)
        error = max(error, abs(1200 * math.log2((lower + count / length) / rate)))
        prior = None
        for offset in range(0, length, 32):
            stop = min(offset + 32, length)
            high = round(stop * fraction) - round(offset * fraction)
            for position, width, value in ((offset, high, lower + 1),
                                           (offset + high, stop - offset - high, lower)):
                if not width or value == prior:
                    continue
                when = frame + position * FPS / 44100
                refined.append((when, channel, address if prior is None else -1,
                                value / units_per_step, left, right))
                prior = value
    refined.sort(key=lambda event: (event[0], event[1]))
    return dict(data, pcm=refined), error
