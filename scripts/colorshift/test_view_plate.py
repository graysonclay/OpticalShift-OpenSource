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
import view_plate_check  # noqa: E402
from view_plate_check import area_columns, check, region_of, sha  # noqa: E402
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


def stub_gcode(plan, layout, skip=None):
    """G-code a perfect slicer would write: one relative-E line through the middle of every planned cell-layer,
    with that cell's tool, in the plate coordinates the layout gives. skip(region, layer): leave out the
    cell-layers it is true for (region as view_plate_check.region_of names it)."""
    origins = [(layout['ox'] + x, layout['oy'] + y)
               for x, y in layout['panel_origins'] + (layout.get('tile_origins') or [])]
    by_layer = {}
    for (kind, i, ag, xs, cells), (ox, oy) in zip(vp.areas(plan), origins):
        kinds = area_columns(plan, kind, i)
        for (c, r, k), tool in cells.items():
            if skip and skip(region_of(plan, kind, i, c, r, k, kinds), k):
                continue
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

    def test_tilt_fit_squeezes_lightness_into_reach(self):
        grid = [['#000000', '#404040', '#808080', '#ffffff']] * 3
        out = mi.fit_tilt(grid, 40., 70., 'lightness')
        self.assertAlmostEqual(out[..., 0].min(), 41., places=6)
        self.assertAlmostEqual(out[..., 0].max(), 69., places=6)
        self.assertTrue(np.allclose(mi.fit_tilt(grid, 40., 70., 'none')[..., 0], [[0, 27.09, 53.59, 100]] * 3, atol=.05))

    def test_tilt_fit_never_stretches_a_picture_that_already_fits(self):
        fit = lambda *row: mi.fit_tilt([list(row)], 40., 78., 'lightness')[0, :, 0]                      # noqa: E731
        self.assertTrue(np.allclose(fit(*['#ffffff'] * 4), 77))                 # a flat picture: white the lightest,
        self.assertTrue(np.allclose(fit(*['#000000'] * 4), 41))                 # black the darkest wall
        self.assertTrue(np.allclose(fit(*['#848484'] * 4), 55.1, atol=.1))      # and one the walls reach stays put
        self.assertTrue(np.allclose(fit(*['#ffffff'] * 300, '#000000'), [77] * 300 + [41]))   # a mark under 1% shows
        out = fit('#f5f5f5', '#f4f4f4')                                         # one step apart stays one step apart
        self.assertTrue(77 >= out[0] > out[1] > 76.5)
        reach = fit('#000000', '#808080', '#ffffff')                            # more contrast than the walls: squeezed
        self.assertTrue(np.allclose(reach, [41, 41 + 36 * .53585, 77], atol=.01))

    def test_tilt_fit_never_turns_light_and_dark_round(self):
        # spools that reach almost one lightness: less than the 2 L* the margins at both ends take
        for hi in (40., 40.5, 41., 41.9, 42., 43.):
            for row in (['#000000', '#808080', '#ffffff'], ['#f5f5f5', '#f7f7f7', '#f9f9f9']):
                out = mi.fit_tilt([row], 40., hi, 'lightness')[0, :, 0]
                self.assertTrue(np.all(np.diff(out) >= 0), (hi, out))
                self.assertTrue(np.all((out >= 40.) & (out <= hi)), (hi, out))

    def test_tilt_range_from_ends_aims_a_black_capped_wall_darker(self):
        # one row: black logo ground, two greys, white. Cap 0 is pure black (reaches L* 33), cap 1 the most common
        # cap (reaches L* 41); the ground sits under the black cap. Today (common) its wall is aimed at L* 42.
        grid = [['#000000', '#404040', '#808080', '#ffffff']]
        reaches = {0: (33., 70.), 1: (41., 70.)}
        picked = [[0, 1, 1, 1]]
        t = mi.tilt_position(grid)
        self.assertEqual(mi.ends_range([t, t], picked, reaches.get), (33., 70.))
        common = mi.fit_tilt(grid, *reaches[1], 'lightness')
        ends = mi.fit_tilt(grid, *mi.ends_range([t, t], picked, reaches.get), 'lightness')
        self.assertAlmostEqual(common[0, 0, 0], 42., places=9)
        self.assertAlmostEqual(ends[0, 0, 0], 34., places=9)            # the black-capped cell, 8 L* darker
        self.assertAlmostEqual(ends[0, 3, 0], common[0, 3, 0], places=9)
        self.assertTrue(np.all(np.diff(ends[0, :, 0]) > 0))               # one mapping: lightness order kept
        # no dark end (a flat image), or a range too narrow: the most common chosen cap's reach
        self.assertEqual(mi.ends_range([np.full((1, 4), .5)], picked, reaches.get), (41., 70.))
        self.assertEqual(mi.ends_range([t], picked, lambda ci: (60., 61.) if ci == 0 else (59., 60.)), (59., 60.))

    def test_tilt_range_from_ends_is_refused_without_the_reach_fit(self):
        with tempfile.TemporaryDirectory() as tmp:
            for extra in (['--tilt-fit', 'none'], ['--tilt-range', '30', '70']):
                with self.assertRaises(SystemExit):
                    mi.main([tmp, 'x', '--top', 'a.png', '--tilt', 'b.png', '--tilt-range-from', 'ends', *extra])

    def test_tilt_aware_cap_drops_a_white_highlight_over_a_black_ground(self):
        white, black, grey = np.ones(3), np.zeros(3), np.full(3, .2)
        caps = [white, (white + black) / 2, black]               # top colour, half way, tilt colour
        floor = .72 * white                                      # the floor cells' part of the period, by area
        args = (floor, .28 * white + floor, [black, black], .28, (.3, .7))
        self.assertEqual(mi.best_cap(caps, *args, 1.), 2)        # the highlight cap would streak the black logo ground
        self.assertEqual(mi.best_cap(caps, *args, 0.), 0)        # weight 0 is the old top-only cap
        # a cap that already matches the tilt image stays the top colour
        self.assertEqual(mi.best_cap([grey, black], .72 * grey, grey, [grey, grey], .28, (.3, .7), 1.), 0)

    def test_front_cap_keeps_the_top_colour_and_only_darkens_streaks(self):
        white, black, red = np.ones(3), np.zeros(3), np.array([.4, .03, .03])
        # a white highlight over the black logo ground: the least blend darker than L* 60
        caps = [white, .75 * white, .5 * white, .25 * white, black]
        self.assertEqual(mi.front_cap(caps, white, [black, black], 60., 0.), 3)
        # a red flower cap over the black ground is not a streak, so it stays red
        self.assertEqual(mi.front_cap([red, red / 2, black], red, [black, black], 60., 3.), 0)
        # ... unless the step toward the logo costs the cap itself almost nothing
        near = red * .97
        self.assertEqual(mi.front_cap([red, near, black], red, [black, black], 60., 3.), 1)


class ImagePlateOptionTests(unittest.TestCase):
    """make_image_plate.py refuses what it cannot plan or print before it plans or writes anything."""

    def setUp(self):
        from PIL import Image
        self._tmp = tempfile.TemporaryDirectory()
        self.d = Path(self._tmp.name)
        for name, size in (('wide', (160, 40)), ('square', (100, 100)), ('tall', (40, 120)), ('pole', (20, 200))):
            im = Image.new('RGB', size, (200, 40, 40))
            im.paste((20, 20, 20), (0, 0, size[0] // 2, size[1]))
            im.save(self.d / f'{name}.png')
        self.out = self.d / 'out'

    def tearDown(self):
        self._tmp.cleanup()

    def run_plate(self, *extra, top='wide', out=None):
        argv = [str(out or self.out), 'T', '--top', str(self.d / f'{top}.png'), '--tilt', str(self.d / 'wide.png'),
                '--width-mm', '40', '--no-build', *extra]
        with contextlib.redirect_stdout(io.StringIO()):
            return mi.main(argv)

    def refused(self, *extra, top='wide'):
        with self.assertRaises(SystemExit) as e:
            self.run_plate(*extra, top=top)
        self.assertFalse(self.out.exists(), 'nothing is written before the options are checked')
        return str(e.exception)

    def test_bad_options_are_refused_up_front(self):
        for extra, words in ((['--label', '5'], '--label must be one of 1 2 3 4'),
                             (['--label', 'U'], '--label must be one of'),
                             (['--tilt-range', '70', '30'], 'HI must be more than 2 L* above LO'),
                             (['--tilt-range', '40', '42'], 'HI must be more than 2'),
                             (['--k-under', '-1'], '--k-under must be 0 or more'),
                             (['--cap-free-de', '-1'], '--cap-free-de must be 0 or more'),
                             (['--cap-layers', '0'], '--cap-layers must be 1 to 6'),
                             (['--cap-layers', '8'], '--cap-layers must be 1 to 6'),
                             (['--floor-cells', '0'], '--floor-cells must be at least 1'),
                             (['--rib-layers', '9'], 'leaves no wall'),
                             (['--rib-layers', '12', '--k-under', '8'], 'use at least 13'),
                             (['--pitch', '0.8'], 'leaves no groove'),
                             (['--optics-cmd', 'provider', '--optics-timeout', '0'], 'more than 0 seconds'),
                             (['--width-mm', '2'], 'width 2 mm is narrower than one 3 mm rib period'),
                             (['--width-mm', '18'], '18 mm is too narrow for the front-strip marks')):
            with self.subTest(extra=extra):
                self.assertIn(words, self.refused(*extra))

    def test_the_front_strip_check_matches_the_3mf_build(self):
        # the narrowest width the check allows builds without overlapping marks, one period less does not
        for label in mi.LABELS:
            n = round(vp.front_strip_too_narrow(1, 3., label) / 3)
            self.assertIsNone(vp.front_strip_too_narrow(n, 3., label))
            self.assertEqual(vp.front_strip_too_narrow(n - 1, 3., label), n * 3.)

    def test_a_plate_larger_than_the_bed_is_refused_with_a_width_that_fits(self):
        self.assertEqual(mi.bed_size(), (260., 260.))
        self.assertEqual(self.refused('--width-mm', '100', top='tall'),
                         'The plate would be 107 x 313 mm, larger than the 260 x 260 mm bed. '
                         'Use a width of 83 mm or less for this picture.')
        # 83 mm (27 ribs, 81 mm wide and 243 mm tall) fits; 84 mm (28 ribs, 252 mm tall) does not
        self.assertEqual(mi.plate_size(83, 1 / 3, 3., 1.), (89., 259.))
        self.assertEqual(mi.plate_size(84, 1 / 3, 3., 1.), (92., 268.))
        self.assertEqual(self.refused('--width-mm', '300', top='wide'),
                         'The plate would be 308 x 91 mm, larger than the 260 x 260 mm bed. '
                         'Use a width of 254 mm or less for this picture.')
        self.assertEqual(self.refused('--width-mm', '50', top='pole'), 'This picture is too tall for the bed at any width.')
        self.assertEqual(self.refused('--width-mm', '100', '--row-mm', '.8', top='tall'),
                         'The plate would be 107 x 312.8 mm, larger than the 260 x 260 mm bed. '
                         'Use a width of 83 mm or less for this picture.')
        self.assertIsNone(mi.bed_problem(252, 4., 3., 1., (260, 260)))          # 260 x 79: exactly the bed's width
        # 218 x 226 mm fits the bed but not beside the prime tower; a square up to 206 x 214 mm does
        self.assertEqual(mi.bed_problem(212, 1., 3., 1., (260, 260)),
                         'The plate would be 218 x 226 mm, which leaves no room for the prime tower on the '
                         '260 x 260 mm bed. Use a width of 200 mm or less for this picture.')
        self.assertEqual((mi.mm(313.75), mi.mm(260.), mi.mm(.25), mi.mm(1.04)), ('313.8', '260', '0.3', '1'))

    def test_the_plate_and_the_prime_tower_never_overlap(self):
        # the brim's outline in the archived slices' G-code (tower saved at 15, 190; 2 and 3 filament changes a layer),
        # moved to where it is saved now and grown for a fourth change
        dx, dy = bp.TOWER_AT[0] - 15, bp.TOWER_AT[1] - 190
        tower = (7.15 - .3 + dx, 182.69 + dy, 52.85 + .3 + dx, 242.5 + 15 + dy)
        self.assertTrue(min(tower) > 0 and max(tower) < 260)
        for pw in range(20, 262, 3):
            for ph in range(20, 262, 3):
                at = bp.place(pw, ph, (260., 260.))
                if at is None:
                    self.assertTrue(pw > 207 and ph > 179.5 or max(pw, ph) > 260, (pw, ph))
                    continue
                x, y = at
                self.assertTrue(x >= 0 and y >= 0 and x + pw <= 260 and y + ph <= 260, (pw, ph))
                self.assertTrue(x > tower[2] + 2.5 or y + ph < tower[1] - 2.5, (pw, ph))
        self.assertEqual(bp.place(107., 82., (260., 260.)), (76.5, 89.))        # the default plate stays centred
        self.assertEqual(bp.place(173., 181., (260., 260.)), (53., 39.5))       # moved right: 9.5 mm, not 41 forward
        self.assertEqual(bp.place(257., 140., (260., 260.)), (1.5, 39.5))       # moved forward

    def test_a_run_into_the_same_folder_overwrites_the_kept_oracle_files(self):
        first = self.run_plate('--keep-oracle-io')
        again = self.run_plate('--keep-oracle-io')
        self.assertEqual(first['panels'], again['panels'])
        self.assertTrue((self.out / 'oracle-caps-request.json').exists())


class SpoolTests(unittest.TestCase):
    """Any spool set: a hex and TD per channel."""
    OTHER = {'name': 'Other set', 'cyan': {'name': 'Cyan', 'hex': '#1090d0', 'td': 4.5},
             'magenta': {'name': 'Magenta', 'hex': '#b02060', 'td': 5}, 'yellow': {'name': 'Yellow', 'hex': '#f8d820', 'td': 6},
             'black': {'name': 'Black', 'hex': '#282828', 'td': 1.2}, 'white': {'name': 'White', 'hex': '#e4e0dc', 'td': 6}}

    def setUp(self):
        import spools as sp
        self.sp = sp

    def test_the_default_set_is_the_example_file(self):
        s = self.sp.load()
        self.assertEqual(s, self.sp.load(ROOT / 'research/colorshift/spools/example-5slot.json'))
        self.assertEqual(set(s), {'name', *self.sp.CHANNELS})
        self.assertEqual([f['hex'] for f in self.sp.filaments(s)], self.sp.colours(s))
        self.assertEqual(optics.load_filaments(), self.sp.filaments(s))

    def test_bad_sets_are_refused_with_the_reason(self):
        good = copy.deepcopy(self.sp.load())
        self.assertEqual(self.sp.check(dict(good, cyan={'hex': '1090d0', 'td': '4.5'}))['cyan'],
                         {'name': 'Cyan', 'hex': '#1090D0', 'td': 4.5})
        for bad, words in ((dict(good, white=None), 'white'), (dict(good, cyan={'hex': '#1090D', 'td': 1}), 'hex'),
                           (dict(good, black={'hex': '#000000', 'td': 0}), 'outside'),
                           (dict(good, magenta={'hex': '#B02060', 'td': 'x'}), 'number'),
                           (dict(good, yellow=None), 'object')):
            if bad.get('white', 1) is None:
                del bad['white']
            with self.assertRaises(SystemExit) as e:
                self.sp.check(bad)
            self.assertIn(words, str(e.exception))

    def test_the_oracle_request_carries_the_spools_as_filaments(self):
        n = self.sp.check(self.OTHER)
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            req, out = t / 'req.json', t / 'out.json'
            req.write_text(json.dumps({'cap_targets': ['#808080'], 'cap_layers': 4, 'bead_layers': 5, 'behind': [0.2]}))
            reply = mv.run_oracle(req, out, None, n)
            sent = json.loads(req.read_text())
        self.assertEqual(sent['filaments'][3], {'name': 'Black', 'hex': '#282828', 'td': 1.2})
        self.assertEqual(sent['cap_layers'], 4)
        self.assertEqual(reply['optics']['tools'][3], 'Black #282828 TD 1.2')

    def plan_with(self, spools):
        plan = json.loads((OUT / 'ViewTest.plan.json').read_text())
        plan['spools'] = spools
        return plan

    def test_the_3mf_names_and_colours_its_slots_from_the_spools(self):
        n = self.sp.check(self.OTHER)
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'p.plan.json'
            p.write_text(json.dumps(self.plan_with(n)))
            vp.write(p, Path(t) / 'p.3mf')
            with zipfile.ZipFile(Path(t) / 'p.3mf') as z:
                ps = json.loads(z.read('Metadata/project_settings.config'))
                ms = z.read('Metadata/model_settings.config').decode()
        self.assertEqual(ps['filament_colour'], self.sp.colours(n))
        self.assertEqual(ps['default_filament_colour'], self.sp.colours(n))
        for name in ('Cyan', 'Magenta', 'Yellow', 'Black', 'White'):
            self.assertIn(f'OpticalShift {name}"', ms)

    def test_spool_names_are_escaped_in_the_3mf(self):
        import xml.dom.minidom as md
        n = self.sp.check(dict(self.OTHER, black={'name': 'Black & "Dark" <K>', 'hex': '#111111', 'td': 1}))
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'p.plan.json'
            p.write_text(json.dumps(self.plan_with(n)))
            vp.write(p, Path(t) / 'p.3mf')
            with zipfile.ZipFile(Path(t) / 'p.3mf') as z:
                doc = md.parseString(z.read('Metadata/model_settings.config'))      # raises if malformed
        names = [m.getAttribute('value') for m in doc.getElementsByTagName('metadata') if m.getAttribute('key') == 'name']
        self.assertIn('OpticalShift Black & "Dark" <K>', names)

    def test_characters_xml_cannot_hold_are_dropped_from_the_3mf(self):
        import xml.dom.minidom as md
        n = self.sp.check(dict(self.OTHER, cyan={'name': 'Blue\x0bTeal\x00', 'hex': '#1090d0', 'td': 4.5}))
        self.assertEqual(n['cyan']['name'], 'Blue\x0bTeal\x00')
        plan = dict(self.plan_with(n), title='Plate \x1b\ufffe\ud800one')
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'p.plan.json'
            p.write_text(json.dumps(plan))
            vp.write(p, Path(t) / 'p.3mf')
            with zipfile.ZipFile(Path(t) / 'p.3mf') as z:
                doc = md.parseString(z.read('Metadata/model_settings.config'))      # raises if malformed
                md.parseString(z.read('3D/3dmodel.model'))
        names = [m.getAttribute('value') for m in doc.getElementsByTagName('metadata') if m.getAttribute('key') == 'name']
        self.assertIn('OpticalShift BlueTeal', names)
        self.assertIn('Plate one', names)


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

    def sliced(self, lines):
        path = OUT / 'stub-sliced.3mf'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('Metadata/plate_1.gcode', '\n'.join(lines) + '\n')
        return path

    def run_main(self, lines):
        """view_plate_check.main on a stub slice: (exit code, report, stderr)."""
        argv = [str(OUT / 'ViewTest.plan.json'), str(OUT / 'ViewTest.3mf'), '--sliced', str(self.sliced(lines))]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = view_plate_check.main(argv)
        return code, json.loads(out.getvalue()), err.getvalue()

    def test_a_slice_missing_the_cap_tops_fails_although_the_plate_is_mostly_sampled(self):
        plan = json.loads((OUT / 'ViewTest.plan.json').read_text())
        layout = json.loads((OUT / 'ViewTest.layout.json').read_text())
        code, report, err = self.run_main(stub_gcode(plan, layout))
        self.assertEqual((code, err, report['wrong']), (0, '', 0))
        top = plan['geometry']['floor_layers'] + plan['geometry']['rib_layers'] - 1
        code, report, err = self.run_main(stub_gcode(plan, layout, skip=lambda region, k: k == top and
                                                     region.endswith('rib cap')))
        self.assertEqual(report['wrong'], 0)
        self.assertGreater(report['sampled'], .95 * report['cell_layers'])     # the plate-wide rule alone passes it
        self.assertEqual(code, 1)
        for panel in ('1', '2', '3'):
            self.assertIn(f'FAIL: panel {panel}: rib cap: ', err)
        self.assertNotIn('rib wall', err)


    def test_arcs_and_relative_moves_are_refused(self):
        plan = json.loads((OUT / 'ViewTest.plan.json').read_text())
        layout = json.loads((OUT / 'ViewTest.layout.json').read_text())
        z = f";Z:{layout['base_mm'] + 13 * bp.STEP:.3f}"
        for bad in ('G2 X10 Y0 I5 J0 E0.5', 'G3 X0 Y0 I-5 J0 E0.5', 'G91'):
            with self.subTest(bad), self.assertRaises(ValueError):
                check(plan, layout, ['M83', z, 'T0', 'G1 X1 Y1', bad, 'G1 X3 Y1 E0.1'])

if __name__ == '__main__':
    unittest.main()
