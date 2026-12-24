"""The open hex + TD optics model (research/colorshift/view/optics.py) and the optics-provider interface."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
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

    def test_coefficients_follow_the_documented_formula(self):
        k, s = optics.coefficients(np.array([0., .5, 1.]), 10.)
        self.assertTrue(np.allclose(s, [.21, .21 + .65, .21 + 1.3]))
        self.assertTrue(np.allclose(k / s, [.96 ** 2 / .08, .48 ** 2 / 1.04, .015 ** 2 / 1.97]))
        self.assertTrue(np.allclose(optics.coefficients(np.ones(3), 10.)[1], .21 + 8 + 1.3))
        k4, s4 = optics.coefficients(np.array([0., .5, 1.]), 2.5)       # a quarter of the TD, twice the K and S
        self.assertTrue(np.allclose(k4, 2 * k) and np.allclose(s4, 2 * s))
        for bad in (0., -1.):
            with self.assertRaises(ValueError):
                optics.coefficients(np.array([.5, .5, .5]), bad)

    def test_a_thick_stack_shows_the_filament_hex_and_the_surface_shine(self):
        for t, f in enumerate(self.filaments):
            thick = self.model.predict([t] * 1000, np.zeros(3))
            want = np.minimum(optics.SHINE + (1 - optics.SHINE) * rs.to_lin(f['hex']), optics.R_MAX)
            self.assertLess(float(np.abs(thick - want).max()), 1e-6, f)
            if t != optics.BLACK:
                self.assertLess(float(rs.de2000(rs.lab(thick), rs.lab(rs.to_lin(f['hex'])))), 3., f)

    def test_a_lower_td_is_more_opaque_for_every_colour(self):
        for h in ('#ffffff', '#000000', '#ffff00', '#808080'):
            t = optics.Model([{'hex': h, 'td': td} for td in (.05, 1., 6., 20.)]).t
            self.assertTrue(np.all(np.diff(t, axis=0) > 0), h)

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

    def test_no_candidate_is_closer_than_the_one_picked(self):
        # Against dE00 to every candidate. Saturated targets are where another colour distance ranks them wrongly:
        # the nearest 24 by plain Lab distance held nothing closer than 38 to #2511a2, whose best is about 16.
        back = self.model.predict([optics.BLACK] * 40, np.zeros(3))
        stacks = optics.on_black(optics.run_stacks(5, 12), optics.BLACK)
        labs = rs.lab(self.model.predict_many(optics.padded(stacks), back))
        rng = np.random.default_rng(0)
        targets = ['#2511a2', '#000000', '#ffffff', '#ff0000', '#00ff00', '#0000ff'] + [
            '#%02x%02x%02x' % tuple(v) for v in rng.integers(0, 256, (60, 3)).tolist()]
        got = optics.nearest(self.model, stacks, back, targets)
        for h in targets:
            de = rs.de2000(labs, rs.lab(rs.to_lin(h))[None, :])
            first = int(np.flatnonzero(de <= de.min() + optics.TIE)[0])
            self.assertEqual(got[h][0], stacks[first], h)
        self.assertLess(float(rs.de2000(rs.lab(got['#2511a2'][1]), rs.lab(rs.to_lin('#2511a2')))), 17)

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


class ProviderGuardTests(unittest.TestCase):
    """--optics-cmd: a stale reply is never reused, a hung provider is stopped, and a reply must answer the request."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = Path(self._tmp.name)
        self.req = self.d / 'req.json'
        self.req.write_text(json.dumps(dict(REQUEST, filaments=optics.load_filaments())))
        self.out = self.d / 'reply.json'
        self.good = mv.run_oracle(self.req, self.d / 'good.json')

    def tearDown(self):
        self._tmp.cleanup()

    def provider(self, body):
        """A provider command that runs `body` with REQUEST and OUT as sys.argv[1:3]."""
        script = self.d / 'provider.py'
        script.write_text('import json, shutil, sys, time\nreq, out = sys.argv[1:3]\n' + body + '\n')
        return f'{Path(sys.executable).as_posix()} {script.as_posix()}'

    def test_a_stale_reply_is_not_reused(self):
        self.out.write_text(json.dumps(self.good))                  # left by an earlier run
        with self.assertRaises(SystemExit) as e:
            mv.run_oracle(self.req, self.out, self.provider('pass'))
        self.assertIn('wrote no reply', str(e.exception))
        self.assertFalse(self.out.exists())

    def test_a_provider_that_hangs_is_stopped(self):
        with self.assertRaises(SystemExit) as e:
            mv.run_oracle(self.req, self.out, self.provider('time.sleep(30)'), timeout=.5)
        self.assertIn('longer than 0.5 s', str(e.exception))
        with mock.patch.dict(os.environ, {mv.OPTICS_TIMEOUT_ENV: '7'}):
            self.assertEqual(mv.optics_timeout(), 7.)
            self.assertEqual(mv.optics_timeout(3), 3.)
        with mock.patch.dict(os.environ, {mv.OPTICS_TIMEOUT_ENV: ''}):
            self.assertEqual(mv.optics_timeout(), 600.)
        for bad in ('soon', '0', '-1'):
            with mock.patch.dict(os.environ, {mv.OPTICS_TIMEOUT_ENV: bad}), self.assertRaises(SystemExit):
                mv.optics_timeout()

    def test_a_failing_provider_is_reported(self):
        with self.assertRaises(SystemExit) as e:
            mv.run_oracle(self.req, self.out, self.provider('sys.exit(3)'))
        self.assertIn('exit status 3', str(e.exception))

    def test_a_reply_that_does_not_answer_the_request_is_refused(self):
        good = self.d / 'good.json'
        self.assertEqual(mv.run_oracle(self.req, self.out, self.provider(f'shutil.copy({str(good)!r}, out)')), self.good)
        cuts = {'a cap target': "r['cap'].pop('#303030')",
                'a behind': "r['walls'].pop('0.2')",
                'the through-black check': "r.pop('cap_through_black_dE00')",
                'one through-black count': "r['cap_through_black_dE00'].pop('4')",
                'black_inf': "r.pop('black_inf')",
                'a pure_top colour': "r['pure_top'].pop('2')",
                'a floor colour': "r['floor']['#808080']['lin'] = [0.5, 0.5]",
                'a tool outside the set': "r['floor']['#808080']['stack'] = [7]",
                'not JSON': None}
        for what, cut in cuts.items():
            body = (f"r = json.load(open({str(good)!r}))\n{cut}\njson.dump(r, open(out, 'w'))" if cut
                    else "open(out, 'w').write('{')")
            with self.subTest(what), self.assertRaises(SystemExit):
                mv.run_oracle(self.req, self.out, self.provider(body))

    def test_windows_commands_keep_their_backslashes(self):
        self.assertEqual(mv.split_command(r'C:\tools\prov.exe --fast', posix=False), [r'C:\tools\prov.exe', '--fast'])
        self.assertEqual(mv.split_command(r'"C:\Program Files\prov.exe" x', posix=False),
                         [r'C:\Program Files\prov.exe', 'x'])
        self.assertEqual(mv.split_command("prov 'a b' c", posix=True), ['prov', 'a b', 'c'])
        with self.assertRaises(SystemExit):
            mv.split_command('   ')


if __name__ == '__main__':
    unittest.main()
