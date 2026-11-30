import unittest
from unittest.mock import patch
import calibration
import esp_monitor


class CalibrationTests(unittest.TestCase):
    def test_grid_concave_and_walls(self):
        room = {'name':'L', 'points':[[0,0],[3,0],[3,1],[1,1],[1,3],[0,3]]}
        points = calibration.grid(room)
        self.assertEqual(len(points), 5)
        self.assertEqual(points[0]['walls'][0]['distance_cm'], 50)
        self.assertNotIn([1.5,1.5], [p['point'] for p in points])

    def test_measurements_deduplicated_and_estimate(self):
        obs = [('a', 1, 1, -50), ('a', 2, 1, -50), ('a', 3, 2, -52), ('b', 1, 4, -70), ('b', 2, 5, -72)]
        fp = calibration.fingerprints(obs, ['a','b'])
        self.assertEqual(fp['a'], {'median':-51, 'count':2})
        points = [{'room':0,'point':p, 'fingerprint':{'a':{'median':-51-i*10}, 'b':{'median':-71-i*10}}} for i,p in enumerate([[.5,.5],[2.5,.5],[.5,2.5]])]
        rooms = [{'name':'A', 'points':[[0,0],[3,0],[3,3],[0,3]]}]
        result = calibration.estimate(obs, points, ['a','b'], rooms)
        self.assertEqual(result['status'], 'estimated')
        intermediate = [('a',1,1,-59),('a',2,2,-59),('b',1,1,-79),('b',2,2,-79)]
        result = calibration.estimate(intermediate, points, ['a','b'], rooms)
        self.assertNotIn(result['point'], [p['point'] for p in points])
        self.assertEqual(calibration.estimate(obs[:3], points, ['a','b'], rooms)['status'], 'unknown')
        self.assertEqual(calibration.estimate(obs, points[:2], ['a','b'], rooms)['status'], 'unknown')

    def test_estimate_concave_room_stays_inside(self):
        room = {'name':'L', 'points':[[0,0],[3,0],[3,1],[1,1],[1,3],[0,3]]}
        points = [{'room':0, 'point':p, 'fingerprint':{'a':{'median':-60},'b':{'median':-70}}} for p in [[.5,.5],[2.5,.5],[.5,2.5]]]
        obs = [('a',1,1,-60),('a',2,2,-60),('b',1,1,-70),('b',2,2,-70)]
        result = calibration.estimate(obs, points, ['a','b'], [room])
        self.assertEqual(result['status'], 'estimated')
        self.assertTrue(calibration.floorplan.inside(room['points'], *result['point']))

    def test_monitor_rejects_old_samples_and_disconnects(self):
        mon = esp_monitor.Monitor(None, None, None)
        mon.connected = True
        with patch('esp_monitor.time.monotonic', return_value=100):
            mon.update('localization/a/measurement', b'{"phone_present":true,"rssi":-60,"sample_age_ms":2000,"sample_id":4}')
            mon.update('localization/a/measurement', b'{"phone_present":true,"rssi":-60,"sample_age_ms":9000,"sample_id":5}')
            mon.update('localization/a/measurement', b'{"phone_present":true,"rssi":-60}')
        self.assertEqual(mon.observations(95), [('a',98,4,-60)])
        mon.disconnect()
        self.assertEqual(mon.observations(0), [])

if __name__ == '__main__':
    unittest.main()
