import json
import socket
import threading
import time
import unittest
from unittest.mock import patch

import app
import esp_monitor


class MonitorTests(unittest.TestCase):
    def test_phone_absent_clears_previous_observations(self):
        mon = esp_monitor.Monitor(None, None, None)
        mon.connected = True
        mon.update('localization/a/measurement', b'{"phone_present":true,"rssi":-60,"sample_age_ms":0,"sample_id":1}')
        self.assertEqual(len(mon.observations(0)), 1)
        mon.update('localization/a/measurement', b'{"phone_present":false,"rssi":null}')
        self.assertEqual(mon.observations(0), [])

    def setUp(self):
        self.monitor = esp_monitor.Monitor(app.connect_mqtt, app.field, app.packet)
        self.monitor.connected = True

    def test_states_expiry_and_unicode(self):
        with patch('esp_monitor.time.monotonic', return_value=100):
            self.monitor.update('localization/esp-küche/status', b'online', True)
            self.monitor.update('localization/esp-küche/measurement', b'{"phone_present":true,"rssi":-93}')
        with patch('esp_monitor.time.monotonic', return_value=105):
            device = self.monitor.snapshot()['devices'][0]
            self.assertEqual(device['name'], 'esp-küche')
            self.assertEqual(device['measurement']['rssi'], -93)
            self.assertEqual(device['age_seconds'], 5)
        with patch('esp_monitor.time.monotonic', return_value=120):
            self.assertIsNone(self.monitor.snapshot()['devices'][0]['measurement'])
        self.monitor.update('localization/esp-küche/status', b'offline')
        self.assertEqual(self.monitor.snapshot()['devices'][0]['status'], 'offline')
        self.monitor.disconnect()
        self.assertEqual(self.monitor.snapshot()['devices'][0]['status'], 'unknown')

    def test_invalid_and_retained_measurements(self):
        self.monitor.update('localization/test/measurement', b'{"phone_present":true,"rssi":-50}', True)
        self.monitor.update('localization/test/measurement', b'{"phone_present":true,"rssi":true}')
        self.monitor.update('localization/test/measurement', b'{"phone_present":false,"rssi":-20}')
        self.monitor.update('localization/test/measurement', b'bad json')
        self.assertEqual(self.monitor.snapshot()['devices'], [])
        self.monitor.update('localization/test/measurement', b'{"phone_present":false,"rssi":null}')
        self.assertFalse(self.monitor.snapshot()['devices'][0]['measurement']['phone_present'])

    def test_session_broker_and_disconnect(self):
        client, broker = socket.socketpair()
        errors = []
        def run():
            try:
                with client:
                    self.monitor.session(client)
            except (ConnectionError, OSError) as exc:
                errors.append(exc)
            finally:
                self.monitor.disconnect()
        thread = threading.Thread(target=run)
        thread.start()
        with broker:
            broker.settimeout(2)
            subscription = broker.recv(1024)
            self.assertIn(b'localization/+/measurement', subscription)
            # Retained status may be received alongside the SUBACK.
            msg = app.packet(0x31, app.field('localization/esp-küche/status') + b'online')
            measurement = app.packet(0x30, app.field('localization/esp-küche/measurement') + b'{"phone_present":true,"rssi":-93}')
            broker.sendall(b'\x90\x04\x00\x01\x00\x00' + msg + measurement)
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                snapshot = self.monitor.snapshot()
                if snapshot['devices'] and snapshot['devices'][0]['measurement']:
                    break
                time.sleep(.01)
            self.assertTrue(snapshot['connected'])
            self.assertEqual(snapshot['devices'][0]['measurement']['rssi'], -93)
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(self.monitor.snapshot()['connected'])
        self.assertIsNone(self.monitor.snapshot()['devices'][0]['measurement'])


if __name__ == '__main__':
    unittest.main()
