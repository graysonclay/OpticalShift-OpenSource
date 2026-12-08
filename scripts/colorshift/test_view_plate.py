"""View test: the any-angle rib model, the 5-slot panel build, and the G-code checker.
The plan comes from the open optics model; a stub writes the G-code, so no slicer is needed."""
import contextlib
import copy
import io
import json
import math
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'research/colorshift/view'))
import ribsim as rs  # noqa: E402
import view_plate as vp  # noqa: E402
from view_plate_check import check, sha  # noqa: E402
import build_image_plate as bp  # noqa: E402
import make_image_plate as mi  # noqa: E402
import make_view_test as mv  # noqa: E402
import optics  # noqa: E402

OUT = None          # the view test planned once for the whole module (setUpModule)


def setUpModule():
    global OUT, _tmp
    _tmp = tempfile.TemporaryDirectory()
    OUT = Path(_tmp.name)
    with contextlib.redirect_stdout(io.StringIO()):
        mv.main([str(OUT)])


def tearDownModule():
    _tmp.cleanup()


def stub_gcode(plan, layout):
    """G-code a perfect slicer would write: one relative-E line through the middle of every planned cell-layer,
    with that cell's tool, in the plate coordinates the layout gives."""
    origins = [(layout['ox'] + x, layout['oy'] + y)
               for x, y in layout['panel_origins'] + (layout.get('tile_origins') or [])]
    by_layer = {}
    for (kind, i, ag, xs, cells), (ox, oy) in zip(vp.areas(plan), origins):
        for (c, r, k), tool in cells.items():
            y = oy + (ag['n_rows'] - 1 - r + .5) * ag['row_mm']
            by_layer.setdefault(k, []).append((tool, ox + xs[c] + .12, ox + xs[c + 1] - .12, y))
    lines = ['M83']
    for k in sorted(by_layer):
        lines.append(f";Z:{layout['base_mm'] + (k + 1) * bp.STEP:.3f}")
        for tool, xa, xb, y in by_layer[k]:
            lines += [f'T{tool}', f'G0 X{xa:.3f} Y{y:.3f}', f'G1 X{xb:.3f} Y{y:.3f} E0.01']
    return lines


class RibModelTests(unittest.TestCase):
    def test_parts_add_up_and_floor_hides_at_the_critical_angle(self):
        w, H, G = .84, 36 * .08, 2.16
        for theta in (5, 20, 30, 36, 37, 45, 52, 60, 75):
            cap, face, floor, d = rs.parts(theta, w, H, G)
            self.assertAlmostEqual(cap + face + floor, 3. * math.cos(math.radians(theta)), places=9)
        crit = math.degrees(math.atan(G / H))
        self.assertGreater(rs.parts(crit - .5, w, H, G)[2], 0)
        self.assertEqual(rs.parts(crit + .5, w, H, G)[2], 0)
        self.assertAlmostEqual(rs.parts(45, w, H, G)[3], G)          # 27 layers of face at 45 degrees
        self.assertEqual(rs.parts(0, w, H, G), (w, 0., G, 0.))

    def test_period_view_weights(self):
        g = {'rib_w': .84, 'rib_layers': 36, 'layer': .08, 'pitch': 3.}
        red, blue, green = np.array([1., 0, 0]), np.array([0, 0, 1.]), np.array([0, 1., 0])
        face = np.array([blue] * 36)
        v = rs.period_view(45, g, red, face, [green] * 3, [.72] * 3)
        self.assertTrue(np.allclose(v, .28 * red + .72 * blue))       # cap share = rib / pitch, no floor
        top = rs.period_view(0, g, red, face, [green] * 3, [.72] * 3)
        self.assertTrue(np.allclose(top, .28 * red + .72 * green))
        steep = rs.period_view(60, g, red, np.array([blue] * 8 + [green] * 28), [green] * 3, [.72] * 3)
        d = 2.16 / math.tan(math.radians(60)) / .08                    # 15.6 layers visible
        self.assertTrue(np.allclose(steep, .28 * red + .72 * (8 * blue + (d - 8) * green) / d))

    def test_ciede2000_reference_pairs(self):
        # Sharma, Wu & Dalal (2005) test data, pairs 1, 7 and 17
        pairs = [((50, 2.6772, -79.7751), (50, 0, -82.7485), 2.0425),
                 ((50, 0, 0), (50, -1, 2), 2.3669),
                 ((50, 2.5, 0), (73, 25, -18), 27.1492)]
        for a, b, want in pairs:
            self.assertAlmostEqual(float(rs.de2000(np.array(a), np.array(b))), want, places=3)


class PanelBuildTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((OUT / 'ViewTest.plan.json').read_text())

    def test_ribs_are_level_and_cores_run_the_full_wall(self):
        g = self.plan['geometry']
        for i, panel in enumerate(self.plan['panels']):
            cells = vp.panel_cells(self.plan, i)
            _, kinds = vp.columns(g, panel['core'])
            heights = {}
            for (c, r, k) in cells:
                heights[c] = max(heights.get(c, 0), k + 1)
            for c, (kind, _, bead) in enumerate(kinds):
                self.assertEqual(heights[c], g['floor_layers'] + (g['rib_layers'] if kind == 'rib' else 0))
            if panel['core'] is not None:
                core_cols = [c for c, kd in enumerate(kinds) if kd[2] == 'core']
                self.assertEqual(len(core_cols), g['n_ribs'])
                for c in core_cols:
                    cap = self.plan['stacks'][panel['cap'][0][kinds[c][1]]]
                    wall_n = g['rib_layers'] - len(cap) - g['k_under']
                    tools = [cells[(c, 0, g['floor_layers'] + k)] for k in range(g['rib_layers'])]
                    self.assertEqual(tools[:wall_n], [panel['core']] * wall_n)
                    self.assertEqual(tools[wall_n:wall_n + g['k_under']], [vp.BLACK] * g['k_under'])
                    self.assertEqual(tools[wall_n + g['k_under']:], cap)

    def test_wall_tiles_are_one_filament_on_black_floors(self):
        g, t = self.plan['geometry'], self.plan['wall_tiles']
        self.assertEqual(t['tools'], [vp.BLUE, vp.PINK, vp.YELLOW, vp.BLACK, vp.WHITE])
        tg = vp.tile_geometry(self.plan)
        _, kinds = vp.columns(tg, None)
        for j, tool in enumerate(t['tools']):
            cells = vp.tile_cells(self.plan, j)
            for c, (kind, _, _) in enumerate(kinds):
                for r in range(tg['n_rows']):
                    col = [cells[(c, r, k)] for k in range(g['floor_layers'] + g['rib_layers']) if (c, r, k) in cells]
                    want = [vp.BLACK] * g['floor_layers'] + ([tool] * g['rib_layers'] if kind == 'rib' else [])
                    self.assertEqual(col, want)
        pw, ph, panels, tiles = vp.layout(self.plan)
        tw = tg['n_ribs'] * g['pitch']
        for (xa, _), (xb, _) in zip(tiles, tiles[1:]):
            self.assertGreaterEqual(xb - xa - tw, 3)               # gaps between tiles
        self.assertLessEqual(tiles[-1][0] + tw, pw - 4)
        self.assertLessEqual(tiles[0][1] + tg['n_rows'] * tg['row_mm'], ph - 4)
        self.assertGreaterEqual(tiles[0][1], panels[0][1] + g['n_rows'] * g['row_mm'] + 3)

    def test_plate_has_no_overlaps_and_five_slots(self):
        plate, _, size = vp.build(self.plan)
        self.assertEqual(bp.overlaps(plate), [])
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'v.3mf'
            bp.write_3mf(plate, size, vp.SHELL, out, 'test', names=vp.NAMES)
            with zipfile.ZipFile(out) as z:
                ms = z.read('Metadata/model_settings.config').decode()
                ps = json.loads(z.read('Metadata/project_settings.config'))
        for slot in range(1, 6):
            self.assertIn(f'<metadata key="extruder" value="{slot}"/>', ms)
        self.assertIn('filament_maps" value="1 1 1 1 1"', ms)
        self.assertEqual(ps['filament_colour'][:4], [f['hex'] for f in optics.load_filaments()][:4])
        self.assertEqual(set(ps['filament_settings_id']), {'Anycubic PLA @Anycubic Kobra X 0.4 nozzle'})


class ImagePlateTests(unittest.TestCase):
    """The 5-slot image planner's wall search, on the view test's oracle."""

    def setUp(self):
        self.oracle = json.loads((OUT / 'oracle.json').read_text())
        self.g = dict(mv.GEOMETRY)
        self.opt = mv.Optics(self.oracle, 0.2, None, 2)
        cap = next(iter(self.oracle['cap'].values()))
        self.cap, self.cap_lin = cap['stack'], np.array(cap['lin'])

    def test_same_tilt_walls_are_one_filament_across_the_rib(self):
        lo, hi = mv.reach(self.g, .84, self.opt, self.cap, self.cap_lin, mi.SOLID)
        lo_all, hi_all = mv.reach(self.g, .84, self.opt, self.cap, self.cap_lin)
        self.assertLessEqual(lo_all, lo)
        self.assertGreaterEqual(hi_all, hi)
        target = np.array([(lo + hi) / 2, 10., 20.])
        pat, cost = mv.plan_wall(self.g, .84, self.opt, self.cap, self.cap_lin, target, target, mi.SOLID)
        self.assertTrue(all(a == b for a, b in pat))
        _, free = mv.plan_wall(self.g, .84, self.opt, self.cap, self.cap_lin, target, target)
        self.assertLessEqual(free, cost + 1e-9)               # all 25 bead pairs can only do as well or better

    def test_tilt_fit_stretches_lightness_into_reach(self):
        grid = [['#000000', '#404040', '#808080', '#ffffff']] * 3
        out = mi.fit_tilt(grid, 40., 70., 'lightness')
        self.assertAlmostEqual(out[..., 0].min(), 41., places=6)
        self.assertAlmostEqual(out[..., 0].max(), 69., places=6)
        self.assertTrue(np.allclose(mi.fit_tilt(grid, 40., 70., 'none')[..., 0], [[0, 27.09, 53.59, 100]] * 3, atol=.05))


class StubSliceTests(unittest.TestCase):
    def test_slice_matches_and_a_swapped_core_is_caught(self):
        plan = json.loads((OUT / 'ViewTest.plan.json').read_text())
        layout = json.loads((OUT / 'ViewTest.layout.json').read_text())
        self.assertEqual(layout['plan_sha256'], sha(OUT / 'ViewTest.plan.json'))
        lines = stub_gcode(plan, layout)
        report = check(plan, layout, lines)
        self.assertEqual(report['wrong'], 0)
        self.assertGreater(report['sampled'], .98 * report['cell_layers'])
        bad = copy.deepcopy(plan)
        bad['panels'][1]['core'] = vp.BLACK                       # White core claimed as black
        report = check(bad, layout, lines)
        self.assertEqual(report['wrong'], report['by_region']['panel 2: rib wall, core bead']['WRONG tool'])
        self.assertEqual(report['wrong'], plan['geometry']['n_rows'] * plan['geometry']['n_ribs'] *
                         (plan['geometry']['rib_layers'] - plan['geometry']['cap_layers'] - plan['geometry']['k_under']))
        bad = copy.deepcopy(plan)
        bad['wall_tiles']['tools'][1] = vp.WHITE                  # the Pink tile claimed as White
        report = check(bad, layout, lines)
        tg = vp.tile_geometry(plan)
        self.assertEqual(report['wrong'], report['by_region']['wall tile White: rib']['WRONG tool'])
        self.assertEqual(report['wrong'], tg['n_rows'] * tg['n_ribs'] * 2 * plan['geometry']['rib_layers'])


if __name__ == '__main__':
    unittest.main()
