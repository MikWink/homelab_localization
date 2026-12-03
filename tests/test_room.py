import unittest
import room


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.devices = [{'device':'a','room':'Wohnzimmer','threshold':-70},
                        {'device':'b','room':'Wohnzimmer','threshold':-75},
                        {'device':'c','room':'Küche','threshold':-65}]
        self.snapshot = {'connected':True, 'devices':[{'name':d['device'],'status':'online'} for d in self.devices]}

    def evaluate(self, values):
        return room.evaluate(self.devices, self.snapshot, [(d,99,i,r) for i,(d,r) in enumerate(values.items())], 100)

    def test_strongest_and_individual_thresholds(self):
        self.assertEqual(self.evaluate({'a':-50,'b':-55,'c':-75})['position']['room'], 'Wohnzimmer')
        self.assertEqual(self.evaluate({'a':-70,'b':-75,'c':-60})['position']['room'], 'Küche')
        self.assertEqual(self.evaluate({'a':-71,'b':-76,'c':-66})['position']['state'], 'none')
        self.assertEqual(self.evaluate({'a':-70,'b':-76,'c':-66})['position']['room'], 'Wohnzimmer')

    def test_missing_stale_offline_and_ties(self):
        self.assertEqual(self.evaluate({'a':-50,'b':-55})['position']['room'], 'Wohnzimmer')
        self.assertEqual(self.evaluate({'a':-50,'b':-55,'c':-50})['position']['state'], 'unknown')
        self.assertEqual(self.evaluate({'a':-50,'b':-50,'c':-60})['position']['room'], 'Wohnzimmer')
        self.assertEqual(room.evaluate(self.devices,self.snapshot,[('a',84,1,-50)],100)['position']['state'], 'unknown')
        self.snapshot['devices'][0]['status'] = 'offline'
        result = self.evaluate({'a':-50,'b':-55,'c':-60})
        self.assertEqual(result['position']['room'], 'Wohnzimmer')
        self.assertEqual(result['devices'][0]['state'], 'unknown')
        self.assertEqual(self.evaluate({'b':-80,'c':-70})['position']['state'], 'none')
        self.assertEqual(self.evaluate({'b':-55})['position']['room'], 'Wohnzimmer')
        self.snapshot['connected'] = False
        self.assertEqual(self.evaluate({'b':-55,'c':-60})['position']['state'], 'unknown')
        self.assertEqual(room.evaluate([],self.snapshot,[],100)['position']['state'], 'unknown')

    def test_single_available_esp_and_weak_signal(self):
        self.assertEqual(self.evaluate({'c':-60})['position']['room'], 'Küche')
        self.assertEqual(self.evaluate({'a':-60})['position']['room'], 'Wohnzimmer')
        self.assertEqual(self.evaluate({'c':-70})['position']['state'], 'none')
        self.assertEqual(self.evaluate({})['position']['state'], 'unknown')
        self.snapshot['devices'][2]['status'] = 'offline'
        self.assertEqual(self.evaluate({'a':-60, 'c':-40})['position']['room'], 'Wohnzimmer')

    def test_validation(self):
        self.assertEqual(room.validate(self.devices), self.devices)
        for bad in [self.devices+[self.devices[0]], [{'device':'a','room':'unknown','threshold':-70}],
                    [{'device':'a','room':'x','threshold':True}], [{'device':'a/#','room':'x','threshold':-70}]]:
            with self.assertRaises(ValueError): room.validate(bad)


if __name__ == '__main__': unittest.main()