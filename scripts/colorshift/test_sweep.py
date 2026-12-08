import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/colorshift'))
from sweep_rectangles import wall_share, winner


class RectangularSearchTest(unittest.TestCase):
    def test_cap_eventually_hides_wall_at_grazing_angle(self):
        self.assertAlmostEqual(wall_share(4,1.2,36,0),0)
        self.assertAlmostEqual(wall_share(4,1.2,36,-45),.64)
        self.assertAlmostEqual(wall_share(4,1.2,36,89),0)

    def test_winners_preserve_t5_at_both_side_angles(self):
        for limit in (.48,.80):
            geometry = winner(limit)
            self.assertGreaterEqual(geometry[1],limit)
            self.assertLess(geometry[0],4)
            for angle in (30,45):
                self.assertGreaterEqual(wall_share(*geometry,angle)+1e-9,wall_share(4,1.2,36,angle))
            self.assertLessEqual(wall_share(*geometry,5),wall_share(4,1.2,36,5)+1e-9)
