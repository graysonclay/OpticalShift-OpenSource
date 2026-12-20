"""The open hex + TD optics model (research/colorshift/view/optics.py) and the optics-provider interface."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'research/colorshift/view'))
import make_view_test as mv  # noqa: E402
import optics  # noqa: E402
import ribsim as rs  # noqa: E402

REQUEST = {'floor_targets': ['#808080', '#d04070', '#f2f2f2'], 'cap_targets': ['#f2f2f2', '#303030'],
           'cap_layers': 4, 'bead_layers': 5, 'behind': [0.0, 0.2], 'rib_layers': 36}


class LayerModelTests(unittest.TestCase):
    def setUp(self):
        self.filaments = optics.load_filaments()
        self.model = optics.Model(self.filaments)

    def test_a_thick_stack_shows_the_filament_hex(self):
        for t, f in enumerate(self.filaments):
            thick = self.model.predict([t] * 1000, np.zeros(3))
            self.assertLess(float(rs.de2000(rs.lab(thick), rs.lab(rs.to_lin(f['hex'])))), 1.5, f)

    def test_td_is_where_the_set_share_of_light_gets_through(self):
        for f in self.filaments:
            r_inf = rs.to_lin(f['hex'])
            _, t = optics.km_layer(r_inf, optics.scattering_for_td(r_inf, f['td']), f['td'])
            self.assertAlmostEqual(float(optics.LUMA @ t), optics.TD_TRANSMITTANCE, places=6)

    def test_layers_conserve_energy_and_get_more_opaque_with_lower_td(self):
        self.assertTrue(np.all(self.model.r + self.model.t <= 1 + 1e-12))
        self.assertTrue(np.all(self.model.r >= 0) and np.all(self.model.t >= 0))
        clear = optics.Model([dict(self.filaments[0], td=20.)])
        dense = optics.Model([dict(self.filaments[0], td=1.)])
        self.assertTrue(np.all(clear.t[0] > dense.t[0]))

    def test_extreme_colours_stay_finite(self):
        m = optics.Model([{'hex': '#000000', 'td': .1}, {'hex': '#ffffff', 'td': 50.}, {'hex': '#ffff00', 'td': 5.}])
        self.assertTrue(np.isfinite(m.r).all() and np.isfinite(m.t).all())

    def test_empty_stack_is_the_backing_and_batch_matches_single(self):
        back = np.array([.2, .3, .4])
        self.assertTrue(np.allclose(self.model.predict([], back), back))
        stacks = [[0], [4, 4, 1], [3, 2, 1, 0]]
        many = self.model.predict_many(optics.padded(stacks), back)
        for s, v in zip(stacks, many):
            self.assertTrue(np.allclose(self.model.predict(s, back), v))

    def test_search_finds_a_stack_that_matches_a_reachable_colour(self):
        back = self.model.predict([optics.BLACK] * 40, np.zeros(3))
        want = rs.to_hex(self.model.predict([4, 4, 1, 1], back))
        (stack, lin), = optics.nearest(self.model, optics.all_stacks(5, 4), back, [want]).values()
        self.assertLess(float(rs.de2000(rs.lab(lin), rs.lab(rs.to_lin(want)))), .5)

    def test_a_stack_on_black_never_starts_with_black_unless_it_is_black_alone(self):
        kept = optics.on_black(optics.all_stacks(5, 4), optics.BLACK)
        self.assertIn([optics.BLACK], kept)
        self.assertTrue(all(s[0] != optics.BLACK for s in kept if len(s) > 1))
        back = self.model.predict([optics.BLACK] * 40, np.zeros(3))
        # what was dropped is a colour a kept stack already gives
        self.assertLess(float(np.abs(self.model.predict([3, 3, 0, 1], back) - self.model.predict([0, 1], back)).max()), 1e-6)

    def test_equal_candidates_resolve_to_the_earlier_stack(self):
        back = self.model.predict([optics.BLACK] * 40, np.zeros(3))
        want = rs.to_hex(self.model.predict([1, 1], back))
        for stacks in ([[1, 1], [2], [1, 1]], [[2], [1, 1], [1, 1]]):
            (stack, _), = optics.nearest(self.model, stacks, back, [want]).values()
            self.assertEqual(stack, [1, 1])
            self.assertEqual(optics.nearest(self.model, stacks, back, [want], shortlist=1)[want][0], [1, 1])

    def test_sequences_are_predicted_on_black(self):
        reply = optics.oracle(dict(REQUEST, floor_targets=[], cap_targets=[], sequences=[[0, 0, 1], [3]]))
        back = self.model.predict([optics.BLACK] * 40, np.zeros(3))
        want = [[round(float(v), 6) for v in self.model.predict(s, back)] for s in ([0, 0, 1], [3])]
        self.assertEqual(reply['sequences_lin'], want)

    def test_floor_candidates_are_runs_within_the_budget(self):
        stacks = optics.run_stacks(5, 12)
        self.assertEqual(len(stacks), len({tuple(s) for s in stacks}))
        self.assertTrue(all(1 <= len(s) <= 12 for s in stacks))
        self.assertTrue(all(sum(a != b for a, b in zip(s, s[1:])) <= 2 for s in stacks))


class OracleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reply = optics.oracle(REQUEST)

    def test_reply_has_every_part_the_planners_read(self):
        r = self.reply
        self.assertEqual(set(r['floor']), set(REQUEST['floor_targets']))
        self.assertEqual(set(r['cap']), set(REQUEST['cap_targets']))
        self.assertTrue(all(len(c['stack']) <= REQUEST['cap_layers'] for c in r['cap'].values()))
        self.assertTrue(all(len(c['stack']) <= 12 for c in r['floor'].values()))
        self.assertEqual(set(r['walls']), {'0.0', '0.2'})
        self.assertEqual(len(r['walls']['0.2']['pair']), 3 * 25)
        self.assertEqual(len(r['walls']['0.2']['solid']), 3 * 5)
        self.assertEqual(r['sequences_lin'], [])
        self.assertEqual(set(r['pure_top']), {str(t) for t in range(5)})
        opt = mv.Optics(r, 0.2, None, 2)                 # what the planners build from it
        self.assertEqual(opt.PL.shape, (25, 3))

    def test_more_black_under_the_cap_hides_more_of_the_wall(self):
        through = [self.reply['cap_through_black_dE00'][str(k)] for k in range(1, 6)]
        self.assertEqual(through, sorted(through, reverse=True))

    def test_an_external_provider_is_run_as_cmd_request_out(self):
        with tempfile.TemporaryDirectory() as d:
            req = Path(d) / 'req.json'
            req.write_text(json.dumps(dict(REQUEST, filaments=optics.load_filaments())))
            cmd = f"{Path(sys.executable).as_posix()} {(ROOT / 'research/colorshift/view/optics.py').as_posix()} oracle"
            ext = mv.run_oracle(req, Path(d) / 'ext.json', cmd)
            own = mv.run_oracle(req, Path(d) / 'own.json')
        self.assertEqual(ext, own)
        self.assertEqual(mv.optics_info(own)['model'], optics.MODEL)


if __name__ == '__main__':
    unittest.main()
