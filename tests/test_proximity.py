import unittest
from unittest.mock import Mock
import proximity


class ProximityTests(unittest.TestCase):
    def setUp(self):
        self.areas = [{'name':'Desk','device':'esp-desk','threshold':-65}, {'name':'Bed','device':'esp-bed','threshold':-70}]
        self.snapshot = {'connected':True,'devices':[{'name':'esp-desk','status':'online'},{'name':'esp-bed','status':'online'}]}

    def state(self, desk=-65, bed=-80):
        return proximity.evaluate(self.areas, self.snapshot, [('esp-desk',99,1,desk),('esp-bed',99,1,bed)], 100)

    def test_threshold_overlap_and_none(self):
        self.assertEqual(self.state()['position']['area'], 'Desk')
        self.assertEqual(self.state(-66,-71)['position']['state'], 'none')
        self.assertEqual(self.state(-64,-69)['position'], {'state':'area', 'area':'Desk'})
        self.assertEqual(self.state(-64,-50)['position']['area'], 'Bed')
        self.assertEqual(self.state(-60,-60)['position']['area'], 'Desk')

    def test_stale_offline_and_disconnected(self):
        obs = [('esp-desk',84,1,-50),('esp-bed',99,1,-80)]
        result = proximity.evaluate(self.areas,self.snapshot,obs,100)
        self.assertEqual(result['position']['state'], 'none')
        self.assertEqual(result['areas'][0]['state'], 'unknown')
        self.snapshot['devices'][1]['status']='offline'
        result = self.state()
        self.assertEqual(result['position'], {'state':'area', 'area':'Desk'})
        self.assertEqual(result['areas'][1]['state'], 'unknown')
        self.assertEqual(proximity.evaluate(self.areas,self.snapshot,[],100)['position']['state'], 'unknown')
        self.snapshot['connected']=False
        self.assertEqual(self.state()['position']['state'], 'unknown')
        self.assertEqual(proximity.evaluate([],self.snapshot,[],100)['position']['state'],'unknown')

    def test_validation(self):
        self.assertEqual(proximity.validate(self.areas), self.areas)
        for bad in [self.areas+[self.areas[0]], [{'name':'x','device':'a','threshold':True}], [{'name':'x','device':'a/#','threshold':-60}]]:
            with self.assertRaises(ValueError): proximity.validate(bad)

    def test_publisher_change_heartbeat_and_failure_retry(self):
        state={'position':{'state':'none','area':None}}
        send=Mock(); publisher=proximity.Publisher(lambda:state,send)
        publisher.tick(1); publisher.tick(5); self.assertEqual(send.call_count,1)
        publisher.tick(11); self.assertEqual(send.call_count,2)
        state['position']={'state':'area','area':'Desk'}
        send.side_effect=OSError('offline')
        with self.assertRaises(OSError): publisher.tick(12)
        send.side_effect=None; publisher.tick(13)
        self.assertEqual(send.call_args.args[1], 'Desk')
        self.assertEqual(proximity.position_payload({'state':'unknown','area':None}), 'unknown')
        self.assertEqual(proximity.position_payload({'state':'none','area':None}), 'none')

if __name__ == '__main__': unittest.main()
