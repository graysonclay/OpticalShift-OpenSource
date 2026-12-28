"""Image plate: prep sampling and orientation, box merging, the 3MF build and the G-code checker.
Synthetic inputs only; no planner or slicer is needed."""
import contextlib
import io
import json
import random
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'research/colorshift/image'))
import build_image_plate as bp  # noqa: E402
import prep_image  # noqa: E402
import image_plate  # noqa: E402
from image_plate import check, extrusion_samples, gcode_lines, sha  # noqa: E402
from metrics import read_meshes, topology  # noqa: E402

C, M, Y, K = 0, 1, 2, 3


def hexrgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def tiny_plan(sides=1):
    """3 ribs x 4 rows; caps of 2 and 4 layers, so walls of 33 and 31 layers keep the tops level."""
    g = dict(prep_image.GEOMETRY, row_mm=1., floor_cells=3, n_ribs=3, n_rows=4, width_mm=9., height_mm=4., sides=sides)
    stacks = [[Y, M], [C, C, Y, Y], [M] * 33, [C, Y] * 15 + [C], [Y] * 31, [C] * 12, [K, M, Y]]
    cap = [[0, 1, 0], [1, 1, 0], [0, 0, 0], [1, 0, 1]]
    wall = [[2 if stacks[c] == stacks[0] else 3 for c in row] for row in cap]
    wall_right = [[2 if stacks[c] == stacks[0] else 4 for c in row] for row in cap]
    floor = [[5 if (r + i) % 2 else 6 for i in range(9)] for r in range(4)]
    return {'geometry': g, 'stacks': stacks, 'cap': cap, 'floor': floor, 'wall_left': wall,
            'wall_right': wall_right if sides == 2 else wall}


class PrepTests(unittest.TestCase):
    def test_orientation_cells_and_sides(self):
        top = Image.new('RGB', (40, 20), (0, 0, 255))
        top.paste((255, 0, 0), (0, 0, 40, 10))                  # image top (far edge) red
        tilt = Image.new('RGB', (40, 20), (0, 0, 0))
        tilt.paste((255, 255, 255), (0, 0, 20, 20))             # left half white
        spec = prep_image.prepare(top, tilt, width_mm=31, row_mm=1., floor_cells=3)
        g, t = spec['geometry'], spec['targets']
        self.assertEqual((g['n_ribs'], g['width_mm'], g['n_rows'], g['sides']), (10, 30., 15, 1))
        self.assertEqual(len(t['floor'][0]), 30)
        self.assertEqual(len(t['cap'][0]), 10)
        self.assertEqual(hexrgb(t['floor'][0][0]), (255, 0, 0))
        self.assertEqual(hexrgb(t['cap'][-1][-1]), (0, 0, 255))
        self.assertEqual(hexrgb(t['tilt_left'][3][0]), (255, 255, 255))
        self.assertEqual(hexrgb(t['tilt_left'][3][-1]), (0, 0, 0))
        self.assertEqual(t['tilt_right'], t['tilt_left'])
        two = prep_image.prepare(top, tilt, Image.new('RGB', (40, 20), (0, 255, 0)), width_mm=31)
        self.assertEqual(two['geometry']['sides'], 2)
        self.assertEqual(hexrgb(two['targets']['tilt_right'][0][0]), (0, 255, 0))

    def test_area_mean_is_linear_light(self):
        im = Image.new('RGB', (2, 1))
        im.putpixel((0, 0), (0, 0, 0))
        im.putpixel((1, 0), (255, 255, 255))
        spec = prep_image.prepare(im, im, width_mm=3, height_mm=1, floor_cells=1)
        # half black, half white across one 3 mm period: linear mean 0.5 is sRGB 188, not 128
        self.assertEqual(hexrgb(spec['targets']['tilt_left'][0][0]), (188, 188, 188))

    def test_high_bit_depth_grey_is_scaled_not_clipped(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as d:
            for value, want in ((32768, 128), (200, 1), (65535, 255)):
                png = Path(d) / f'grey{value}.png'
                Image.fromarray(np.full((4, 6), value, np.uint16)).save(png)
                with Image.open(png) as im:
                    self.assertEqual(im.mode, 'I;16')
                self.assertEqual(prep_image.load(png).getpixel((0, 0)), (want,) * 3)
        for mode, raw in (('I;16B', '>u2'), ('I', '<i4')):
            im = Image.frombuffer(mode, (3, 2), np.full((2, 3), 32768, raw).tobytes(), 'raw', mode, 0, 1)
            self.assertEqual(prep_image.to_rgb(im).getpixel((0, 0)), (128, 128, 128), mode)
        f = Image.fromarray(np.array([[0., .5, 1., 2.]], np.float32))
        self.assertEqual(f.mode, 'F')
        self.assertEqual([prep_image.to_rgb(f).getpixel((x, 0))[0] for x in range(4)], [0, 128, 255, 255])

    def test_palette_with_alpha_is_composited(self):
        pa = Image.new('PA', (2, 1))
        pa.putpalette([0, 0, 0] * 256)
        pa.putpixel((0, 0), (0, 0))                              # palette black, fully transparent
        pa.putpixel((1, 0), (0, 255))                            # palette black, opaque
        im = prep_image.to_rgb(pa)
        self.assertEqual((im.getpixel((0, 0)), im.getpixel((1, 0))), ((255, 255, 255), (0, 0, 0)))

    def test_downsampling_is_linear_light(self):
        # a fine black/white checkerboard, 10x the raster resolution: shrinking it must average in linear light
        im = Image.new('RGB', (300, 100))
        im.putdata([(255,) * 3 if (x + y) % 2 else (0,) * 3 for y in range(100) for x in range(300)])
        spec = prep_image.prepare(im, im, width_mm=3, height_mm=1, floor_cells=1)
        for v in hexrgb(spec['targets']['tilt_left'][0][0]):
            self.assertAlmostEqual(v, 188, delta=1)


class MergeTests(unittest.TestCase):
    def test_boxes_cover_every_cell_exactly_once(self):
        rnd = random.Random(7)
        cells = {(c, r, k): rnd.choice((C, M, Y, K, K, K)) for c in range(6) for r in range(5) for k in range(8)
                 if not (c == 2 and k > 5)}
        boxes = bp.merge(cells)
        seen = {}
        for t, c0, c1, r0, r1, k0, k1 in boxes:
            for c in range(c0, c1):
                for r in range(r0, r1):
                    for k in range(k0, k1):
                        self.assertNotIn((c, r, k), seen)
                        seen[(c, r, k)] = t
        self.assertEqual(seen, cells)
        self.assertLess(len(boxes), len(cells))


class BuildTests(unittest.TestCase):
    def test_level_ribs_and_closed_solids(self):
        for sides in (1, 2):
            plan = tiny_plan(sides)
            cells = bp.cell_tools(plan)
            xs, kinds = bp.column_edges(plan['geometry'])
            for col, (kind, p, i) in enumerate(kinds):
                height = max(k for (c, _, k) in cells if c == col) + 1
                self.assertEqual(height, 12 + 36 if kind == 'rib' else 12)
            # row 1, first rib (4-layer cap): with two sides the right half carries the right-hand wall
            self.assertEqual(cells[(1, 1, 12)], Y if sides == 2 else C)
            self.assertEqual(cells[(0, 1, 12)], C)
            # row 0, first rib has the 2-layer cap, so its 33-layer wall still ends level with the others
            self.assertEqual([cells[(0, 0, k)] for k in range(44, 48)], [M, K, Y, M])
            with tempfile.TemporaryDirectory() as d:
                out = Path(d) / 'tiny.3mf'
                plate, boxes, size = bp.build(plan)
                self.assertEqual(bp.overlaps(plate), [])
                bp.write_3mf(plate, size, ROOT / 'research/colorshift/source-settings', out, 'test')
                topology(read_meshes(out))

    def test_overlap_check_finds_an_injected_box(self):
        plate, _, _ = bp.build(tiny_plan())
        plate.box(C, bp.MARGIN + .2, 14, .4, 1, bp.BASE + 13 * bp.STEP, .3)   # into the first rib
        self.assertTrue(bp.overlaps(plate))

    def test_short_wall_is_refused(self):
        plan = tiny_plan()
        plan['stacks'][3] = plan['stacks'][3][:-1]
        with self.assertRaises(AssertionError):
            bp.cell_tools(plan)


class CheckerTests(unittest.TestCase):
    def gcode(self, plan, layout, swap=None, skip=None):
        """One extruding move along Y through the middle of every cell-layer, with its planned tool. skip(c, r, k):
        leave that cell-layer out."""
        g = plan['geometry']
        xs, _ = bp.column_edges(g)
        rx, ry = layout['ox'] + layout['relief_origin'][0], layout['oy'] + layout['relief_origin'][1]
        by_layer = {}
        for (c, r, k), t in bp.cell_tools(plan).items():
            if skip and skip(c, r, k):
                continue
            by_layer.setdefault(k, []).append((c, r, t if (c, r, k) != swap else (t + 1) % 4))
        lines = ['M83']
        for k in sorted(by_layer):
            lines.append(f';Z:{layout["base_mm"] + (k + 1) * bp.STEP:.2f}')
            for c, r, t in sorted(by_layer[k], key=lambda v: v[2]):
                x = rx + (xs[c] + xs[c + 1]) / 2
                y = ry + (g['n_rows'] - 1 - r) * g['row_mm']
                lines += [f'T{t}', f'G1 X{x:.3f} Y{y + .2:.3f}', f'G1 X{x:.3f} Y{y + .8:.3f} E0.02']
        return lines

    def test_planned_paths_pass_and_a_swapped_cell_fails(self):
        plan = tiny_plan(2)
        layout = {'ox': 80., 'oy': 90., 'relief_origin': [bp.MARGIN, bp.MARGIN + bp.STRIP], 'base_mm': bp.BASE}
        ok = check(plan, layout, self.gcode(plan, layout))
        self.assertEqual((ok['wrong'], ok['sampled'], ok['cell_layers']), (0, len(bp.cell_tools(plan)), len(bp.cell_tools(plan))))
        bad = check(plan, layout, self.gcode(plan, layout, swap=(1, 2, 20)))
        self.assertEqual(bad['wrong'], 1)
        self.assertEqual(bad['first_errors'][0]['layer_above_base'], 21)

    def run_main(self, plan, lines):
        """image_plate.main on a stub slice of `lines`: (exit code, report, stderr)."""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'p.json').write_text(json.dumps(plan))
            (d / 'm.3mf').write_bytes(b'model')
            (d / 'm.layout.json').write_text(json.dumps(dict(self.LAYOUT, plan_sha256=sha(d / 'p.json'))))
            with zipfile.ZipFile(d / 's.3mf', 'w') as z:
                z.writestr('Metadata/plate_1.gcode', '\n'.join(lines) + '\n')
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = image_plate.main([str(d / 'p.json'), str(d / 'm.3mf'), '--sliced', str(d / 's.3mf')])
        return code, json.loads(out.getvalue()), err.getvalue()

    LAYOUT = {'ox': 80., 'oy': 90., 'relief_origin': [bp.MARGIN, bp.MARGIN + bp.STRIP], 'base_mm': bp.BASE}

    def test_a_slice_missing_the_cap_tops_fails_although_the_plate_is_mostly_sampled(self):
        plan = tiny_plan(2)
        self.assertEqual(self.run_main(plan, self.gcode(plan, self.LAYOUT))[::2], (0, ''))
        top = plan['geometry']['floor_layers'] + plan['geometry']['rib_layers'] - 1
        code, report, err = self.run_main(plan, self.gcode(plan, self.LAYOUT, skip=lambda c, r, k: k == top))
        self.assertEqual(report['wrong'], 0)
        self.assertGreater(report['sampled'], .95 * report['cell_layers'])     # the plate-wide rule alone passes it
        self.assertEqual(code, 1)
        self.assertIn('FAIL: rib column, cap: ', err)
        self.assertNotIn('rib below cap', err)
        # one floor cell's stack gone (1 of 36 floor cells, 12 of 432 floor cell-layers: under 5%) still passes
        code, _, err = self.run_main(plan, self.gcode(plan, self.LAYOUT, skip=lambda c, r, k: (c, r) == (2, 0) and k < 12))
        self.assertEqual((code, err), (0, ''))
        # three of them (36 of 432, over 5%) do not
        code, _, err = self.run_main(plan, self.gcode(plan, self.LAYOUT, skip=lambda c, r, k: c == 2 and r < 3 and k < 12))
        self.assertEqual(code, 1)
        self.assertIn('FAIL: groove floor: 36 of 432 cell-layers have no toolpath', err)


class WriterAndCheckerTests(unittest.TestCase):
    def test_unused_filament_gets_no_object(self):
        plate = bp.Plate()
        plate.box(C, 0, 0, 5, 5, 0, 1)
        plate.box(Y, 6, 0, 5, 5, 0, 1)
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'two.3mf'
            bp.write_3mf(plate, (12, 6), ROOT / 'research/colorshift/source-settings', out, 'test')
            with zipfile.ZipFile(out) as z:
                ms = z.read('Metadata/model_settings.config').decode()
        self.assertIn('<metadata key="extruder" value="1"/>', ms)
        self.assertIn('<metadata key="extruder" value="3"/>', ms)
        self.assertNotIn('<metadata key="extruder" value="2"/>', ms)
        self.assertIn('filament_maps" value="1 1 1 1"', ms)          # one entry per slot, used or not
        with self.assertRaises(ValueError):
            bp.write_3mf(bp.Plate(), (12, 6), ROOT / 'research/colorshift/source-settings', Path(d) / 'none.3mf', 'test')

    def test_checker_fails_when_the_slice_covers_nothing(self):
        plan = tiny_plan()
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'p.json').write_text(json.dumps(plan))
            (d / 'm.3mf').write_bytes(b'model')
            (d / 'm.layout.json').write_text(json.dumps({
                'ox': 80., 'oy': 90., 'relief_origin': [bp.MARGIN, bp.MARGIN + bp.STRIP], 'base_mm': bp.BASE,
                'plan_sha256': sha(d / 'p.json')}))
            with zipfile.ZipFile(d / 's.3mf', 'w') as z:
                z.writestr('Metadata/plate_1.gcode', '; empty slice\nM83\n')
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = image_plate.main([str(d / 'p.json'), str(d / 'm.3mf'), '--sliced', str(d / 's.3mf')])
        self.assertEqual(code, 1)
        self.assertIn('FAIL: only 0 of', err.getvalue())


class GcodeTests(unittest.TestCase):
    def test_absolute_extrusion_is_refused(self):
        lines = [';Z:0.52', 'T0', 'M83', 'G1 X1 Y1', 'G1 X2 Y1 E0.1']
        self.assertEqual(len(list(extrusion_samples(lines, .44, 4))), 20)
        with self.assertRaises(ValueError):
            list(extrusion_samples(lines + ['M82', 'G1 X3 Y1 E5.2'], .44, 4))

    def test_arcs_and_relative_moves_are_refused(self):
        lines = [';Z:0.52', 'T0', 'M83', 'G28', 'G90', 'G21', 'G92 E0', 'G1 X1 Y1', 'G1 X2 Y1 E0.1']
        self.assertEqual(len(list(extrusion_samples(lines, .44, 4))), 20)
        for bad in ('G2 X10 Y0 I5 J0 E0.5', 'G3 X0 Y0 I-5 J0 E0.5', 'G91', 'G91 ; relative', 'G2'):
            with self.subTest(bad), self.assertRaises(ValueError):
                list(extrusion_samples(lines + [bad, 'G1 X3 Y1 E0.1'], .44, 4))

    def test_tool_changes_are_read_with_two_digits_or_a_comment(self):
        for change, want in (('T1', 1), ('T10', 10), ('T1 ; load filament', 1), ('T12;x', 12), ('T255', 0), ('T1000', 0)):
            with self.subTest(change):
                lines = [';Z:0.52', 'T0', 'M83', 'G1 X1 Y1', change, 'G1 X2 Y1 E0.1']
                self.assertEqual({tool for _, _, _, tool, _ in extrusion_samples(lines, .44, 4)}, {want})


class SlicedFileTests(unittest.TestCase):
    def sliced(self, d, plates):
        out = Path(d) / 's.3mf'
        with zipfile.ZipFile(out, 'w') as z:
            z.writestr('3D/3dmodel.model', '')
            for n in plates:
                z.writestr(f'Metadata/plate_{n}.gcode', f'; plate {n}\nM83\n')
        return out

    def refused(self, *args):
        with self.assertRaises(SystemExit) as e:
            gcode_lines(*args)
        return str(e.exception)

    def test_one_plate_is_read_whatever_its_number(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(gcode_lines(self.sliced(d, [3])), ['; plate 3', 'M83'])

    def test_several_plates_are_never_guessed_between(self):
        with tempfile.TemporaryDirectory() as d:
            two = self.sliced(d, [2, 1])                         # plate 2 comes first in the archive
            self.assertIn('--plate', self.refused(two))
            self.assertEqual(gcode_lines(two, 1)[0], '; plate 1')
            self.assertEqual(gcode_lines(two, 2)[0], '; plate 2')
            self.assertIn('no sliced plate 5', self.refused(two, 5))

    def test_a_plain_gcode_file_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'a.gcode'
            f.write_text('; plain\nM83\n', encoding='utf-8')
            self.assertEqual(gcode_lines(f), ['; plain', 'M83'])
            self.assertIn('one plate', self.refused(f, 1))

    def test_a_name_in_another_encoding_does_not_stop_the_check(self):
        with tempfile.TemporaryDirectory() as d:
            text = '; filament Caf\u00e9\nM83\n'.encode('latin-1')
            (Path(d) / 'a.gcode').write_bytes(text)
            with zipfile.ZipFile(Path(d) / 'a.3mf', 'w') as z:
                z.writestr('Metadata/plate_1.gcode', text)
            for name in ('a.gcode', 'a.3mf'):
                self.assertEqual(gcode_lines(Path(d) / name)[1], 'M83', name)

    def test_a_missing_or_unsliced_file_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIn('no sliced file at', self.refused(Path(d) / 'missing.3mf'))
            self.assertIn('holds no G-code', self.refused(self.sliced(d, [])))
            f = Path(d) / 'broken.3mf'
            f.write_bytes(b'not a zip')
            self.assertIn('neither', self.refused(f))


if __name__ == '__main__':
    unittest.main()
