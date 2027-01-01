"""One-chip assignment tests using synthetic gate intervals only."""
import unittest
from types import SimpleNamespace

from scripts.vgmkit.jy_allocate import Gate, PAIRS, allocate, miles_gates
from scripts.vgmkit.melody import LineNote, Role, classify


class AssignmentTests(unittest.TestCase):
    def assign(self, notes):
        plan = allocate(notes)
        self.assertEqual(len(plan), len(notes))
        free = [0] * 18
        for note, voice in zip(notes, plan):
            self.assertLess(note.t, voice.stop)
            self.assertLessEqual(voice.stop, note.stop)
            self.assertIn(voice.operators, (2, note.op))
            slots = [voice.slot]
            if voice.operators == 4:
                self.assertIn(voice.slot, PAIRS)
                slots.append(voice.slot + 3)
            for slot in slots:
                self.assertIn(slot, range(18))
                self.assertLessEqual(free[slot], note.t)
                free[slot] = voice.stop
        return plan

    def test_dynamic_pairs(self):
        notes = [Gate(0, 4, 4, 4, 10)] * 6
        notes += [Gate(4, 5, 5, 4, 10)] * 18
        notes += [Gate(5, 8, 8, 4, 10)] * 6
        self.assertEqual([v.operators for v in self.assign(notes)],
                         [4] * 6 + [2] * 18 + [4] * 6)

    def test_many_short_attacks_cannot_displace_two_melodies(self):
        notes = [Gate(0, 100, 100, 4, 1, role=role)
                 for role in (Role.LEAD, Role.MELODY)]
        for tick in range(0, 100, 5):
            notes += [Gate(tick, tick+5, tick+5, 4, 10**6)] * 6
        plan = self.assign(notes)
        self.assertEqual([v.operators for v in plan[:2]], [4, 4])
        self.assertEqual([v.stop for v in plan[:2]], [100, 100])

    def test_one_available_pair_goes_to_the_lead(self):
        notes = [Gate(0, 12, 12, 4, 1, role=Role.LEAD),
                 Gate(0, 12, 12, 4, 100, role=Role.MELODY)]
        notes += [Gate(0, 12, 12, 2, 2)] * 15
        self.assertEqual([v.operators for v in self.assign(notes)], [4] + [2] * 16)

    def test_role_is_independent_of_patch_and_follows_handoff(self):
        notes = []
        for t in range(0, 240, 20):
            notes += [LineNote("A" if t < 120 else "B", t, t+17, 50+t//20),
                      LineNote("chord", t, t+6, 78), LineNote("chord", t, t+6, 85),
                      LineNote("drums", t, t+8, 90+t//20, percussion=True)]
        expected = [Role.LEAD] + [Role.BACKING] * 3
        self.assertEqual(classify(notes, 120), expected * 12)
        for patch in (0, 74, 106):
            part = [SimpleNamespace(t=i*30, end=i*30+25, stop=i*30+25,
                                    op=4, patch=patch, c=5, key=58+i,
                                    on=(0x95, 58+i, 77), msgs=[]) for i in range(5)]
            self.assertTrue(all(g.role == Role.LEAD for g in miles_gates(part)))
            explicit = miles_gates(part, roles={5: Role.BACKING})
            self.assertTrue(all(g.role == Role.BACKING for g in explicit))

    def test_key_pressure_protects_the_lead_before_the_counterline(self):
        notes = [Gate(0, 10, 10, 2, 1, role=Role.LEAD),
                 Gate(0, 12, 12, 2, 2, role=Role.MELODY)]
        notes += [Gate(0, 13, 13, 2, 100)] * 16 + [Gate(6, 8, 8, 2, 1)]
        plan = self.assign(notes)
        self.assertEqual([v.stop for v in plan[:2]], [10, 12])
        self.assertEqual(sum(v.stop == 6 for v in plan), 1)

    def test_bend_preserved_across_later_chord(self):
        plain = SimpleNamespace(t=0, end=20, stop=20, op=4, patch=0, c=0,
                                on=(0x90, 60, 96), msgs=[])
        bent = SimpleNamespace(**vars(plain))
        bent.msgs = [(7, 10, (0xE0, 0, 80))]
        notes = [Gate.from_miles(plain), Gate.from_miles(bent)]
        notes += [Gate(5, 9, 9, 2, 10)] * 15
        plan = self.assign(notes)
        self.assertEqual([v.operators for v in plan[:2]], [2, 4])
        self.assertEqual([v.stop for v in plan], [n.stop for n in notes])

    def test_pedal_before_key(self):
        notes = [Gate(0, 4, 90, 2, 100), Gate(0, 6, 6, 2, 1)]
        notes += [Gate(5, 10, 10, 2, 1)] * 17
        self.assertEqual([v.stop for v in self.assign(notes)], [5, 6] + [10] * 17)

    def test_late_key_release_first(self):
        notes = [Gate(0, 21, 21, 2, 1)] * 17 + [Gate(0, 7, 7, 2, 1)]
        notes += [Gate(6, 9, 9, 2, 1)]
        self.assertEqual([v.stop for v in self.assign(notes)], [21] * 17 + [6, 9])

    def test_pedal_can_yield_one_slot_to_a_paired_lead(self):
        notes = [Gate(0, 2, 21, 2, 100)] + [Gate(0, 21, 21, 2, 1)] * 16
        notes += [Gate(3, 10, 10, 4, 1, role=Role.LEAD)]
        plan = self.assign(notes)
        self.assertEqual((plan[0].stop, plan[-1].operators), (3, 4))

    def test_held_lead_survives_an_overlapping_chord(self):
        notes = [Gate(0, 16, 16, 2, 1, role=Role.LEAD)]
        notes += [Gate(0, 36, 36, 2, 1, role=Role.MELODY)]
        notes += [Gate(0, 71, 71, 2, 1)] * 16 + [Gate(8, 14, 14, 2, 1)]
        plan = self.assign(notes)
        self.assertEqual(plan[0].stop, 16)
        self.assertEqual(sum(v.stop == 8 for v in plan), 1)

    def test_reject_impossible_and_malformed_inputs(self):
        self.assertEqual(allocate([]), [])
        for notes in ([Gate(0, 3, 3, 4, 1)] * 19, [Gate(0, 0, 4, 4, 2)],
                      [Gate(2, 3, 3, 2, 10), Gate(1, 2, 2, 2, 10)]):
            with self.assertRaises(ValueError):
                allocate(notes)
