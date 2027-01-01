"""Classify source phrases before allocating a limited set of chip voices.

Use a stable source part or voice ID, never the already allocated chip slot.
All times are in the caller's ticks. Pitches are in semitones. An adapter
can provide explicit roles where the score or driver identifies a part.
"""
from collections import defaultdict
from dataclasses import dataclass
from enum import IntEnum
from statistics import median


class Role(IntEnum):
    BACKING = 0
    MELODY = 1
    LEAD = 2


@dataclass(frozen=True)
class LineNote:
    part: object
    start: int
    end: int
    pitch: float
    percussion: bool = False
    bent: bool = False
    role: Role | None = None


def classify(notes, ticks_per_second):
    """Return roles in input order, following handoffs between phrases.

    A sustained line with independent, changing pitches is a better
    candidate than rapid chord stabs or a repeated pitch. An upper line
    in a chord can still carry the tune. No patch number implies a role.
    """
    if ticks_per_second <= 0:
        raise ValueError("Invalid time base")
    by_part = defaultdict(list)
    roles = [Role.BACKING] * len(notes)
    for i, n in enumerate(notes):
        if n.end <= n.start:
            raise ValueError("Empty source interval")
        if n.role is not None:
            roles[i] = Role(n.role)
        if not n.percussion:
            by_part[n.part].append(i)
    if not by_part:
        return roles
    # The relative register is only a tie breaker. A lower solo must
    # still beat a higher, repeated accompaniment.
    center = median(median(notes[i].pitch for i in ids) for ids in by_part.values())
    candidates = []
    for ids in by_part.values():
        ids.sort(key=lambda i: notes[i].start)
        low = median(notes[i].pitch for i in ids) < center - 15
        phrases = []
        end = None
        for i in ids:
            n = notes[i]
            if end is None or n.start > end + 1.25 * ticks_per_second:
                phrases.append([])
            phrases[-1].append(i)
            end = max(end or n.end, n.end)
        for phrase in phrases:
            group = [notes[i] for i in phrase]
            duration = median(n.end - n.start for n in group) / ticks_per_second
            last = group[0].start
            coverage = 0
            top = {}
            for n in group:
                coverage += max(0, n.end - max(n.start, last))
                last = max(last, n.end)
                top[n.start] = max(n.pitch, top.get(n.start, n.pitch))
            pitches = list(top.values())
            mono = coverage / sum(n.end - n.start for n in group)
            moving = sum(a != b for a, b in zip(pitches, pitches[1:]))
            motion = moving / max(1, len(pitches) - 1)
            register = max(-1., min(1., (median(pitches) - center) / 12))
            sustained = min(1., duration / .25)
            bent = any(n.bent for n in group)
            score = 3 * mono + 2 * motion + 2 * sustained + register + 2 * bent
            if not bent and (not moving or score < 4.4 or
                             (duration < .125 and mono < .8)):
                continue
            # For dense block chords only reserve the upper voice. The
            # other tones still participate in the normal allocation.
            for i in phrase:
                n = notes[i]
                if n.role is not None:
                    continue
                if mono < .48 and n.pitch < top[n.start] and not n.bent:
                    continue
                roles[i] = Role.MELODY
                candidates.append((i, score, low))

    # Score activity in a short neighborhood, including brief rests.
    # The choice for a note lasts until release even during a handoff.
    width = max(1, round(ticks_per_second))
    best = {}
    for i, score, _ in candidates:
        n = notes[i]
        for k in range(n.start // width, (n.end - 1) // width + 1):
            best[k] = max(score, best.get(k, 0))
    for i, score, low in candidates:
        n = notes[i]
        if n.bent or score == best[n.start // width]:
            roles[i] = Role.LEAD
        elif low and not n.bent:
            roles[i] = Role.BACKING
    return roles
