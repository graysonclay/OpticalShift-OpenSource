"""The --sliced checks of rectangular.py (CS3, CS4), shape_bench.py (CS5) and recipe_bench.py (recipe controls) can
fail: each passes its archived Kobra X slice and refuses a copy of it with two filaments swapped. Only the slice
checks run here (the mesh checks are the CI steps' job), so each test takes a few seconds. No slicer runs."""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / 'research/colorshift'
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(D))
import recipe_bench  # noqa: E402
import rectangular  # noqa: E402
import shape_bench  # noqa: E402


def swapped(src, dst, a=0, b=1):
    """A copy of the sliced 3MF src with tools Ta and Tb swapped in its G-code."""
    ta, tb = f'\nT{a}\n'.encode(), f'\nT{b}\n'.encode()
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as out:
        for n in z.namelist():
            data = z.read(n)
            if n.endswith('.gcode'):
                assert ta in data and tb in data, (src, a, b)
                data = data.replace(ta, b'\nTX\n').replace(tb, ta).replace(b'\nTX\n', tb)
            out.writestr(n, data)
    return dst


class SliceCheckerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.bad = Path(self._tmp.name) / 'swapped.3mf'

    def tearDown(self):
        self._tmp.cleanup()

    def archived(self, folder, name):
        layout = json.loads((D / folder / f'{name}.layout.json').read_text())
        return D / folder / f'{name}-Kobra-X-sliced.3mf', layout

    def test_cs3_check_layers(self):
        sliced, layout = self.archived('cs3-print', 'CS3')
        report = rectangular.sliced_report(sliced, layout)
        self.assertEqual(report['slice_sha256'], rectangular.sha(sliced))
        with self.assertRaisesRegex(ValueError, 'missing/wrong material'):
            rectangular.check_layers(swapped(sliced, self.bad), layout)

    def test_cs4_check_layers(self):
        from sweep_rectangles import variants
        sliced, layout = self.archived('cs4-print', 'CS4')
        rectangular.sliced_report(sliced, layout, variants())
        with self.assertRaisesRegex(ValueError, 'missing/wrong material'):
            rectangular.check_layers(swapped(sliced, self.bad), layout, variants())

    def test_cs5_shape_bench_sliced(self):
        shapes = shape_bench.finalists(shape_bench.search())
        sliced, layout = self.archived('cs5-print', 'CS5')
        report, tiles = shape_bench.sliced_report(sliced, layout, shapes)
        self.assertEqual(set(tiles), {f'T{i}' for i in range(len(shapes))})
        self.assertTrue(all(t['max_width_error_mm'] <= .12 for t in tiles.values()))
        with self.assertRaisesRegex(ValueError, 'missing/wrong material'):
            shape_bench.sliced_report(swapped(sliced, self.bad), layout, shapes)

    def test_recipe_controls_sliced(self):
        sliced, layout = self.archived('recipe-control-print', 'Recipe-controls')
        recipe_bench.sliced_report(sliced, layout)
        # the controls use tools 0 to 2; swapping the two wall filaments, or a cap and a wall one, is caught
        for a, b in ((0, 1), (1, 2)):
            with self.subTest(swap=(a, b)), self.assertRaisesRegex(ValueError, 'missing/wrong material'):
                recipe_bench.check_layers(swapped(sliced, self.bad, a, b), layout, [(3, .48, 27)] * 9,
                                          recipe_bench.RECIPES)


if __name__ == '__main__':
    unittest.main()
