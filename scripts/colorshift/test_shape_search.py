import unittest
from shape_bench import ANGLES, finalists, search
from shape_search import CONTROL, Shape
from sweep_rectangles import wall_share


class ShapeTests(unittest.TestCase):
    def test_reference_matches_independent_rectangle_formula(self):
        angles=(0,5,10,-25,45,55,85,89)
        for angle,coverage in zip(angles,CONTROL.shares(angles)):
            self.assertAlmostEqual(coverage, wall_share(3,.8,27,angle))

    def test_light_projection_limits(self):
        self.assertEqual(CONTROL.shaded_floor(0),0)
        self.assertAlmostEqual(CONTROL.shaded_floor(45), min(2.2,2.4)/3)
        self.assertAlmostEqual(CONTROL.shaded_floor(-30),CONTROL.shaded_floor(30))

    def test_exposed_slopes_leak_wall_recipe_overhead(self):
        shape=Shape('taper',3,1.2,.32,27)
        self.assertAlmostEqual(shape.shares([0])[0],.32/3)

    def test_shortlist_has_shadow_matched_improvement(self):
        candidate=finalists(search())[6]
        self.assertLess(candidate.shares([5])[0],CONTROL.shares([5])[0]/2)
        self.assertGreater(candidate.shares([45])[0],CONTROL.shares([45])[0])
        self.assertLessEqual(candidate.shaded_floor(30),CONTROL.shaded_floor(30)+1e-8)
