#!/usr/bin/env python3
"""The app's reference cases (app/src/tests/golden, written by make_app_golden.py) are complete, consistent with
each other and current: this Python still makes the same pictures, targets, plan and 3MF files. A failure here
after a planner or model change means: run make_app_golden.py again and port the change to app/src/opticalshift.

Every colour in a case is [sim]."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'research/colorshift/view'))
sys.path.insert(0, str(ROOT / 'scripts/colorshift'))
import make_app_golden as mg  # noqa: E402
import optics  # noqa: E402
import spools as sp  # noqa: E402

GOLDEN = mg.GOLDEN


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def close(a, b, tol, path=''):
    """Paths where two JSON values differ; numbers may differ by tol."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [p for k in sorted(set(a) | set(b)) for p in
                (close(a[k], b[k], tol, f'{path}/{k}') if k in a and k in b else [f'{path}/{k}'])]
    if isinstance(a, list) and isinstance(b, list):
        return [f'{path} length'] if len(a) != len(b) else \
            [p for i, (x, y) in enumerate(zip(a, b)) for p in close(x, y, tol, f'{path}/{i}')]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return [] if abs(a - b) <= tol else [path]
    return [] if a == b else [path]


class CommittedCases(unittest.TestCase):
    """What is in the tree, without running the planner."""

    def test_every_case_is_complete_and_nothing_else_is_there(self):
        self.assertEqual(sorted(p.name for p in GOLDEN.iterdir()), sorted([*mg.CASES, 'inputs']))
        self.assertEqual(sorted(p.name for p in (GOLDEN / 'inputs').iterdir()),
                         ['front.png', 'other-spools.json', 'tilt-right.png', 'tilt.png'])
        for key, c in mg.CASES.items():
            with self.subTest(case=key):
                d = GOLDEN / key
                want = {k.format(name=c['name']) for k in mg.KEEP} | {'threemf.json', 'case.json'}
                self.assertEqual({p.name for p in d.iterdir()}, want)
                case = load(d / 'case.json')
                self.assertEqual((case['name'], case['width_mm'], case['options']), (c['name'], mg.WIDTH_MM, c['options']))
                for k in ('top', 'tilt', 'tilt_right', 'spools'):
                    self.assertTrue(case[k] is None or (GOLDEN / case[k]).is_file(), k)

    def test_plans_name_this_model_the_case_spools_and_the_committed_pictures(self):
        for key, c in mg.CASES.items():
            with self.subTest(case=key):
                d = GOLDEN / key
                plan = load(d / f"{c['name']}.plan.json")
                spool_set = sp.load(GOLDEN / 'inputs' / c['spools'] if c['spools'] else None)
                self.assertEqual(plan['optics']['model'], optics.MODEL)
                self.assertEqual(plan['optics']['tools'], sp.labels(spool_set))
                self.assertEqual(plan['spools'], spool_set)
                self.assertEqual(plan['evidence'], '[sim]')
                pictures = {'top': 'front.png', 'tilt': 'tilt.png', **({'tilt_right': c['tilt_right']} if c['tilt_right'] else {})}
                self.assertEqual(set(plan['sources']), set(pictures))
                for role, name in pictures.items():
                    self.assertEqual(plan['sources'][role], {'name': name, 'sha256': sha(GOLDEN / 'inputs' / name)})

    def test_the_layout_is_the_plans_and_the_3mf_listing_is_whole(self):
        for key, c in mg.CASES.items():
            with self.subTest(case=key):
                d = GOLDEN / key
                self.assertEqual(load(d / f"{c['name']}.layout.json")['plan_sha256'], sha(d / f"{c['name']}.plan.json"))
                files = load(d / 'threemf.json')['files_sha256']
                self.assertEqual(sorted(files), sorted([
                    '[Content_Types].xml', '_rels/.rels', '3D/_rels/3dmodel.model.rels', '3D/3dmodel.model',
                    '3D/Objects/opticalshift.model', 'Metadata/model_settings.config', 'Metadata/project_settings.config']))
                self.assertTrue(all(len(h) == 64 for h in files.values()))

    def test_requests_and_replies_belong_to_the_plan(self):
        for key, c in mg.CASES.items():
            with self.subTest(case=key):
                d = GOLDEN / key
                plan, targets = load(d / f"{c['name']}.plan.json"), load(d / f"{c['name']}.targets.json")
                g = plan['geometry']
                for req_name, reply_name in (('oracle-request.json', 'oracle-response.json'),
                                             ('oracle-caps-request.json', 'oracle-caps.json')):
                    req, reply = load(d / req_name), load(d / reply_name)
                    self.assertEqual(req['filaments'], sp.filaments(plan['spools']))
                    self.assertEqual(reply['optics']['model'], optics.MODEL)
                    self.assertEqual(set(reply['floor']), set(req['floor_targets']))
                    self.assertEqual(set(reply['cap']), set(req['cap_targets']))
                    self.assertEqual(set(reply['walls']), {repr(float(b)) for b in req['behind']})
                first = load(d / 'oracle-request.json')
                self.assertEqual((first['floor_layers'], first['bead_layers']), (g['floor_layers'], g['bead_layers']))
                self.assertEqual((targets['geometry']['n_ribs'], targets['geometry']['n_rows']), (g['n_ribs'], g['n_rows']))
                    # every stack the plan prints uses the five slots only
                self.assertTrue(all(stack and all(t in range(5) for t in stack) for stack in plan['stacks']))

    def test_the_translucent_black_case_warns_instead_of_failing(self):
        # c is planned with a black too clear to hide the walls under the caps in 5 layers: the plan records it
        c = mg.CASES['c-other-spools-ends']
        plan = load(GOLDEN / 'c-other-spools-ends' / f"{c['name']}.plan.json")
        self.assertEqual(plan['geometry']['k_under'], 5)
        self.assertGreater(plan['cap_through_black_dE00']['5'], 4)
        a = mg.CASES['a-front-caps']
        plan = load(GOLDEN / 'a-front-caps' / f"{a['name']}.plan.json")
        self.assertLessEqual(plan['cap_through_black_dE00'][str(plan['geometry']['k_under'])], 4)


class CurrentCases(unittest.TestCase):
    """The committed cases are what this tree makes now."""

    def test_pictures_and_spools_are_the_ones_the_generator_draws(self):
        with tempfile.TemporaryDirectory() as tmp:
            mg.write_inputs(Path(tmp))
            for f in sorted((Path(tmp) / 'inputs').iterdir()):
                with self.subTest(file=f.name):
                    if f.suffix == '.png':      # compare pixels: the PNG bytes may differ between Pillow builds
                        from PIL import Image
                        import numpy as np
                        a, b = np.asarray(Image.open(f)), np.asarray(Image.open(GOLDEN / 'inputs' / f.name))
                        self.assertEqual(a.shape, b.shape)
                        self.assertLessEqual(int(np.abs(a.astype(int) - b.astype(int)).max()), 1)
                    else:
                        self.assertEqual(load(f), load(GOLDEN / 'inputs' / f.name))

    def regenerates(self, key):
        # planned from the committed pictures, so a platform's last-bit differences in drawing them do not matter
        c = mg.CASES[key]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / 'inputs').mkdir()
            for f in (GOLDEN / 'inputs').iterdir():
                (out / 'inputs' / f.name).write_bytes(f.read_bytes())
            d = mg.run(out, key)
            self.assertEqual(close(load(d / f"{c['name']}.targets.json"), load(GOLDEN / key / f"{c['name']}.targets.json"), 0), [])
            self.assertEqual(close(load(d / 'oracle-request.json'), load(GOLDEN / key / 'oracle-request.json'), 0), [])
            new, old = load(d / f"{c['name']}.plan.json"), load(GOLDEN / key / f"{c['name']}.plan.json")
            self.assertEqual(close(new, old, 2e-6), [])
            if (d / f"{c['name']}.plan.json").read_bytes() == (GOLDEN / key / f"{c['name']}.plan.json").read_bytes():
                self.assertEqual(load(d / 'threemf.json'), load(GOLDEN / key / 'threemf.json'))


# One test per case, so run_tests.py can plan them side by side. A new case gets its test by being in mg.CASES.
for _key in mg.CASES:
    setattr(CurrentCases, f"test_{_key.replace('-', '_')}_regenerates_to_the_same_targets_plan_and_3mf",
            lambda self, key=_key: self.regenerates(key))


if __name__ == '__main__':
    unittest.main()
