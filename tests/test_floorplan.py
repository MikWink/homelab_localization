import unittest
import floorplan


def room(name, points):
    return {'name': name, 'points': points}


class FloorplanTests(unittest.TestCase):
    def test_device_placement_and_old_plans(self):
        plan = {'grid': .5, 'rooms': [room('Wohnzimmer', [[0,0],[4,0],[4,3],[0,3]])],
                'devices': [{'id': 'esp-küche', 'name': 'Küche', 'room': 0, 'walls': [3,0],
                             'distances': [1, .5], 'point': [1, .5]}]}
        self.assertEqual(floorplan.validate(plan), plan)
        for change in ({'point': [3, .5]}, {'distances': [2, .5]}, {'room': 1}, {'id': 'bad/part'}, {'walls': [1,0], 'distances': [3,.5]}):
            bad = {**plan, 'devices': [{**plan['devices'][0], **change}]}
            with self.subTest(change=change), self.assertRaises(ValueError):
                floorplan.validate(bad)
        with self.assertRaises(ValueError):
            floorplan.validate({**plan, 'devices': plan['devices'] * 2})

    def test_adjacent_and_concave_rooms(self):
        plan = {'grid': .5, 'rooms': [room('L', [[0,0],[4,0],[4,2],[2,2],[2,4],[0,4]]), room('Next', [[4,0],[6,0],[6,2],[4,2]])]}
        self.assertEqual(floorplan.validate(plan), plan)

    def test_overlap_and_containment_rejected(self):
        a = room('A', [[0,0],[4,0],[4,4],[0,4]])
        for points in ([[2,2],[5,2],[5,5],[2,5]], [[1,1],[2,1],[2,2],[1,2]], [[0,0],[4,0],[4,4],[0,4]]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                floorplan.validate({'grid': .5, 'rooms': [a, room('B', points)]})

    def test_bad_shapes_and_values(self):
        for points in ([[0,0],[1,1],[1,2],[0,2]], [[0,0],[4,0],[4,4],[2,4],[2,0],[0,0],[0,4]], [[0,0],[4,0],[2,0],[2,2],[0,2]]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                floorplan.validate({'grid': .5, 'rooms': [room('bad', points)]})
        for grid in [0, float('nan'), True, 6]:
            with self.subTest(grid=grid), self.assertRaises(ValueError):
                floorplan.validate({'grid': grid, 'rooms': []})

    def test_shared_edge_with_extra_vertex(self):
        floorplan.validate({'grid': 1, 'rooms': [room('A', [[0,0],[2,0],[2,1],[2,2],[0,2]]), room('B', [[2,0],[4,0],[4,2],[2,2]])]})
