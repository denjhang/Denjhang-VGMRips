"""Offline note assignment for one YMF262. Time is in integer XMIDI ticks.

Notes are in source order. A note supplies the start tick t, physical key
release end, pedal release stop, a bent flag, preferred operator count op, and
a priority for retaining its preferred sound. The result keeps the same
order. A paired voice uses the returned channel plus the channel three above.

Requires NumPy and scipy.optimize.milp (SciPy 1.9 or later).
"""
from bisect import bisect_right
from dataclasses import dataclass
from itertools import groupby

if __package__:
    from .melody import LineNote, Role, classify
else:
    from melody import LineNote, Role, classify

PAIRS = (0, 1, 2, 9, 10, 11)
SINGLES = (6, 7, 8, 15, 16, 17)


@dataclass(frozen=True)
class Gate:
    t: int
    end: int
    stop: int
    op: int
    priority: int
    bent: bool = False
    role: Role = Role.BACKING

    @classmethod
    def from_miles(cls, note, role=Role.BACKING):
        """Velocity and duration break ties within a role, never across roles."""
        bent = any(msg[0] >> 4 == 14 for _, _, msg in note.msgs)
        if bent:
            weight = 40
        elif note.c == 9 and note.key in (35, 36, 38, 40):
            weight = 3
        else:
            weight = 2
        duration = min(240, note.end - note.t)
        value = (64 + duration) * (96 + note.on[2]) * weight
        return cls(note.t, note.end, note.stop, note.op, value, bent, Role(role))

    @property
    def rank(self):
        return self.role, self.bent


def miles_gates(notes, *, roles=None, ticks_per_second=120):
    """Look at the whole score. Optional channel roles use zero-based indices."""
    gates = [Gate.from_miles(n) for n in notes]
    lines = [LineNote((n.c, n.patch), n.t, n.end, n.key, n.c == 9, g.bent,
                      (roles or {}).get(n.c)) for n, g in zip(notes, gates)]
    return [Gate.from_miles(n, r) for n, r in zip(notes, classify(lines, ticks_per_second))]


@dataclass(frozen=True)
class Voice:
    slot: int
    operators: int
    stop: int


def release_times(notes):
    """Protect held keys first, then pedal tails. Never discard a new attack."""
    stops = [q.stop for q in notes]
    sounding = []
    for t, group in groupby(range(len(notes)), key=lambda i: notes[i].t):
        incoming = list(group)
        sounding = [i for i in sounding if stops[i] > t]
        # Reserve extra slots only at the expense of pedal tails.
        combined = sounding + incoming
        held = sum(notes[i].end > t for i in combined)
        protected = sum((notes[i].bent or notes[i].role == Role.LEAD)
                        and notes[i].op == 4 and notes[i].end > t
                        for i in combined)
        limit = min(18, max(held, 18 - min(6, protected)))
        excess = len(combined) - limit
        if len(incoming) > 18:
            raise ValueError(f"More than 18 attacks at tick {t}")
        if excess > 0:
            def cost(i):
                n = notes[i]
                if n.end <= t:
                    return 0, n.rank, n.end, n.t, i
                # Never take a held lead while a lower line can yield.
                # Within that constraint prefer keys close to release.
                return 1, n.role == Role.LEAD, (n.end - t - 1) // 12, n.rank, n.end - t, n.priority, i
            victims = set(sorted(sounding, key=cost)[:excess])
            for i in victims:
                stops[i] = t
            sounding = [i for i in sounding if i not in victims]
        sounding.extend(incoming)
    return stops


def preferred(notes, stops):
    """Choose the most valuable whole notes under the changing pair budget.

    Each note already needs one slot. A four-operator sound needs one more.
    Capacity can only shrink on attack ticks. Each decision column has a
    single consecutive run of ones, so the interval LP has integral vertices.
    """
    candidate = [i for i, q in enumerate(notes) if q.op == 4]
    if not candidate:
        return set()
    import numpy as np
    from scipy.optimize import linprog
    from scipy.sparse import csc_matrix

    ticks = sorted({q.t for q in notes})
    start = np.searchsorted(ticks, [q.t for q in notes])
    end = np.searchsorted(ticks, stops)
    demand = np.cumsum(np.bincount(start, minlength=len(ticks)+1) -
                       np.bincount(end, minlength=len(ticks)+1))[:-1]
    budget = np.minimum(6, 18-demand)
    if min(budget) < 0:
        raise ValueError("Gate count exceeds one chip")
    offsets = [0]
    indices = []
    for i in candidate:
        indices.extend(range(start[i], end[i]))
        offsets.append(len(indices))
    m = csc_matrix((np.ones(len(indices)), indices, offsets),
                   shape=(len(ticks), len(candidate)))
    # Freeze each tier before filling the remaining capacity. Otherwise
    # enough short accompaniment notes can outbid one long melody note,
    # no matter how large its fixed bonus is.
    selected = set()
    for rank in sorted({notes[i].rank for i in candidate}, reverse=True):
        cols = [j for j, i in enumerate(candidate) if notes[i].rank == rank]
        tier = m[:, cols]
        usage = np.asarray(tier.sum(axis=1)).ravel()
        if np.any(usage > budget):
            costs = [-notes[candidate[j]].priority for j in cols]
            result = linprog(costs, A_ub=tier, b_ub=budget, bounds=(0, 1), method="highs-ds")
            if not result.success or np.max(np.abs(result.x-np.rint(result.x))) > 1e-6:
                raise RuntimeError(result.message)
            usage = tier @ np.rint(result.x)
            cols = [j for j, x in zip(cols, result.x) if x > .5]
        budget -= usage.astype(int)
        selected.update(candidate[j] for j in cols)
    return selected


def _place(notes, stops, four, peak, relaxed):
    # Keep a permanently paired core. Use the other pairs only when the
    # second half is free throughout the life of the note.
    steady = min(6, 18-peak)
    reservations = [[] for _ in range(6)]
    ready = [-10000] * 18
    result = [None] * len(notes)
    for i in sorted(four, key=lambda i: (notes[i].t, -stops[i], i)):
        t = notes[i].t
        free = [p for p in range(6) if ready[PAIRS[p]] <= t]
        def rank(p):
            # Concentrate pair use on a few lanes but leave release time.
            age = t-ready[PAIRS[p]]
            return (p >= steady, age < 3, p if p >= steady else 0,
                    -min(age, 48), p)
        pair = min(free, key=rank)
        ch = PAIRS[pair]
        ready[ch] = stops[i]
        result[i] = Voice(ch, 4, stops[i])
        reservations[pair].append((t, stops[i], i))

    if four and peak > 6 and not relaxed:
        actual = _distribute(notes, stops, four, reservations, result)
        if actual is not None:
            return actual, None
    ready = [-10000] * 18
    last_pair = [-10000] * 6
    next_index = [0] * 6
    for i in sorted(range(len(notes)), key=lambda i: (notes[i].t, -stops[i], i)):
        n = notes[i]
        if i in four:
            continue
        t = n.t
        free = []
        clashes = []
        for ch in SINGLES:
            if ready[ch] <= t:
                free.append(((0, ready[ch], ch), ch))
        for p, res in enumerate(reservations):
            k = next_index[p]
            while k < len(res) and res[k][1] <= t:
                last_pair[p] = res[k][1]
                k += 1
            next_index[p] = k
            block = res[k] if k < len(res) else None
            for ch in (PAIRS[p], PAIRS[p]+3):
                if ready[ch] > t:
                    continue
                if block and block[0] < stops[i]:
                    clashes.append(block[2])
                    continue
                age = t-max(ready[ch], last_pair[p])
                # Favor previously unpaired slots and group split voices.
                rank = (1 if age >= 3 else 2, -p, ready[ch], ch)
                free.append((rank, ch))
        if not free:
            # A two-slot hole can be fragmented. Remove the least valuable
            # conflicting reservation and rebuild with the same gate lengths.
            if not clashes:
                raise ValueError("No legal two-operator channel")
            victim = min(clashes, key=lambda j: (notes[j].rank, notes[j].priority, j))
            return None, victim
        ch = min(free)[1]
        ready[ch] = stops[i]
        result[i] = Voice(ch, 2, stops[i])
    return result, None


def allocate(notes: list[Gate]) -> list[Voice]:
    """Assign ordered gates to channel numbers 0 through 17, preserving attacks."""
    if not notes:
        return []
    if any(q.t < 0 or q.t >= q.end or q.end > q.stop or q.op not in (2, 4)
           or q.priority <= 0 for q in notes):
        raise ValueError("Invalid gate, operator count or priority")
    if any(a.t > b.t for a, b in zip(notes, notes[1:])):
        raise ValueError("Expected nondecreasing attack times")
    stops = release_times(notes)
    starts = [n.t for n in notes]
    ends = sorted(stops)
    peak = max(i+1-bisect_right(ends, t) for i,t in enumerate(starts))
    four = preferred(notes, stops)
    relaxed = False
    while True:
        result, demote = _place(notes, stops, four, peak, relaxed)
        relaxed = True
        if result is not None:
            return result
        four.remove(demote)


def _distribute(notes, stops, four, reservations, result):
    """Reserve six independent voices and pairs in whole-note intervals.

    A four-op candidate owns one pair and can relinquish one half to a
    two-op voice. A two-op gate keeps its physical lane until note-off.
    """
    import numpy as np
    from scipy.optimize import milp, LinearConstraint, Bounds
    from scipy.sparse import csc_matrix

    single = [i for i in range(len(notes)) if i not in four]
    pair = {i:p for p, res in enumerate(reservations) for _,_,i in res}
    ticks = sorted({q.t for q in notes})
    starts = np.searchsorted(ticks, [n.t for n in notes])
    ends = np.searchsorted(ticks, stops)
    nt = len(ticks)
    capacity = np.array([2]*(6*nt) + [6]*nt + [1]*len(single))
    for i in four:
        capacity[pair[i]*nt+starts[i]:pair[i]*nt+ends[i]] -= 1
    low = np.full(len(capacity), -np.inf)
    low[7*nt:] = 1
    idx, offsets, costs, choices = [], [0], [], []
    def add(i, p, benefit, on=None):
        idx.extend(range(p*nt+starts[i], p*nt+ends[i]))
        if on is not None:
            idx.append(7*nt+on)
        offsets.append(len(idx))
        costs.append(-benefit)
        choices.append((i,p))
    # Even below twelve notes, a long single voice can block a later
    # paired voice. Give one retained lead more value than every other
    # line combined. Derive the two bounds from this score.
    detail = sum(notes[i].priority for i in four) / 100 + len(single)*.06
    melody = max(1e6, detail + 1)
    lead = max(1e9, detail + melody * sum(notes[i].role == Role.MELODY for i in four) + 1)
    bonus = {Role.LEAD: lead, Role.MELODY: melody, Role.BACKING: 0}
    for i in sorted(four):
        add(i, pair[i], bonus[notes[i].role] + notes[i].priority / 100)
    for j, i in enumerate(single):
        for p in range(7):
            # Prefer fixed channels and higher pairs to reduce mode switches.
            add(i,p,p*0.01,j)
    matrix = csc_matrix((np.ones(len(idx)),idx,offsets),
                        shape=(len(low),len(costs)))
    # Lock bend patches. If the preferred pairing is impossible, relax
    # the least valuable notes together instead of undoing one local pair.
    required = [int(i in four and notes[i].bent)
                for i, _ in choices]
    sol = milp(costs, integrality=1, bounds=Bounds(required,1),
               constraints=LinearConstraint(matrix,low,capacity),
               options={"time_limit": 6., "mip_rel_gap": 1e-10})
    if sol.x is None or np.max(np.abs(sol.x - np.rint(sol.x))) > 1e-6:
        return None
    decisions = {i:p for x,(i,p) in zip(sol.x,choices) if x > .5}
    ready = [-10000]*18
    for i in sorted(range(len(notes)),key=lambda j:(notes[j].t,-stops[j],j)):
        if i in four and i in decisions:
            ch = PAIRS[pair[i]]
            assert max(ready[ch],ready[ch+3]) <= notes[i].t
            ready[ch] = ready[ch+3] = stops[i]
            continue
        p = pair[i] if i in four else decisions[i]
        allowed = SINGLES if p==6 else (PAIRS[p],PAIRS[p]+3)
        ch = min(allowed, key=lambda c: ready[c])
        assert ready[ch] <= notes[i].t
        ready[ch] = stops[i]
        result[i] = Voice(ch,2,stops[i])
    return result
