import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
import time
from unittest.mock import patch
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data_patch = patch.object(app, 'DATA_DIR', Path(self.temp.name))
        self.data_patch.start()
        self.addCleanup(self.data_patch.stop)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)
        self.host = f'127.0.0.1:{self.server.server_port}'

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        try:
            conn.request(method, path, body, headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read().decode()
        finally:
            conn.close()

    def post(self, topic='localization/test', message='hello', origin=None, token=None):
        token = token or app.TOKEN
        return self.request('POST', '/publish', urlencode({'csrf': token, 'topic': topic, 'message': message}), {
            'Content-Type': 'application/x-www-form-urlencoded', 'Origin': origin or 'http://' + self.host,
            'Cookie': 'csrf=' + app.TOKEN,
        })

    def test_routes_and_offline_status(self):
        with patch.object(app, 'connect_mqtt', side_effect=OSError):
            status, headers, body = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn('Unavailable or not configured', body)
        self.assertIn('id="proximity"', body)
        self.assertNotIn('id="floorplan"', body)
        self.assertIn('Keine Daten', body)
        self.assertIn('class="light offline"', body)
        self.assertIn('SameSite=Strict', headers['Set-Cookie'])
        self.assertEqual(self.request('GET', '/health')[0], 200)
        self.assertEqual(self.request('GET', '/missing')[0], 404)

    def test_online_mqtt_status(self):
        with patch.object(app, 'broker_status', return_value='Connected successfully'):
            status, _, body = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn('class="light online"', body)

    def test_esp_api_and_script(self):
        with patch.object(app.monitor, 'snapshot', return_value={'connected': True, 'devices': [{'name': 'esp-küche'}]}):
            status, headers, body = self.request('GET', '/api/esps')
        self.assertEqual(status, 200)
        self.assertIn('application/json', headers['Content-Type'])
        self.assertEqual(json.loads(body)['devices'][0]['name'], 'esp-küche')
        self.assertEqual(self.request('GET', '/esp_monitor.js')[0], 200)

    def test_proximity_config_persistence_and_conflict(self):
        headers = {'Content-Type':'application/json','Origin':'http://'+self.host,'Cookie':'csrf='+app.TOKEN,'X-CSRF-Token':app.TOKEN}
        areas = [{'name':'Desk','device':'esp-desk','threshold':-65}]
        payload = json.dumps({'revision':0,'areas':areas})
        self.assertEqual(self.request('POST','/api/proximity',payload,headers)[0],200)
        self.assertEqual(self.request('POST','/api/proximity',payload,headers)[0],409)
        self.assertEqual(self.request('POST','/api/proximity',payload,{**headers,'Origin':'http://evil.example'})[0],403)
        data=json.loads(self.request('GET','/api/proximity')[2])
        self.assertEqual(data['areas'][0]['device'],'esp-desk')
        self.assertEqual(data['position']['state'],'unknown')
        self.assertEqual(self.request('GET','/proximity.js')[0],200)

    def test_floorplan_persistence_conflict_and_csrf(self):
        plan = {'grid': 0.5, 'rooms': [{'name': 'Wohnzimmer', 'points': [[0,0],[4,0],[4,3],[0,3]]}]}
        payload = json.dumps({'revision': 0, 'plan': plan})
        headers = {'Content-Type': 'application/json', 'Origin': 'http://' + self.host,
                   'Cookie': 'csrf=' + app.TOKEN, 'X-CSRF-Token': app.TOKEN}
        self.assertEqual(self.request('POST', '/api/floorplan', payload, headers)[0], 200)
        self.assertEqual(self.request('POST', '/api/floorplan', payload, headers)[0], 409)
        result = json.loads(self.request('GET', '/api/floorplan')[2])
        self.assertEqual(result, {'revision': 1, 'plan': plan})
        self.assertEqual(self.request('POST', '/api/floorplan', payload, {**headers, 'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(self.request('GET', '/floorplan.js')[0], 200)

    def test_room_config_persistence_and_conflict(self):
        headers = {'Content-Type':'application/json','Origin':'http://'+self.host,'Cookie':'csrf='+app.TOKEN,'X-CSRF-Token':app.TOKEN}
        devices = [{'device':'esp-a','room':'Küche','threshold':-75}]
        payload = json.dumps({'revision':0,'devices':devices})
        self.assertEqual(self.request('POST','/api/room',payload,headers)[0], 200)
        self.assertEqual(self.request('POST','/api/room',payload,headers)[0], 409)
        self.assertEqual(self.request('POST','/api/room',payload,{**headers,'Origin':'http://evil.example'})[0], 403)
        result = json.loads(self.request('GET','/api/room')[2])
        self.assertEqual(result['devices'][0]['room'], 'Küche')
        self.assertEqual(result['position']['state'], 'unknown')
        self.assertEqual(self.request('GET','/room.js')[0], 200)

    def test_floorplan_device_persists(self):
        plan = {'grid': .5, 'rooms': [{'name': 'Küche', 'points': [[0,0],[4,0],[4,3],[0,3]]}],
                'devices': [{'id':'esp-küche', 'name':'Küche ESP', 'room':0, 'walls':[3,0], 'distances':[1,.5], 'point':[1,.5]}]}
        headers = {'Content-Type':'application/json', 'Origin':'http://' + self.host,
                   'Cookie':'csrf=' + app.TOKEN, 'X-CSRF-Token':app.TOKEN}
        self.assertEqual(self.request('POST', '/api/floorplan', json.dumps({'revision':0,'plan':plan}), headers)[0], 200)
        self.assertEqual(json.loads(self.request('GET', '/api/floorplan')[2])['plan'], plan)

    def test_calibration_session_persists_and_cancel(self):
        plan = {'grid': .5, 'rooms': [{'name':'Raum','points':[[0,0],[3,0],[3,3],[0,3]]}],
                'devices': [{'id':'a','name':'A','room':0,'walls':[3,0],'distances':[1,1],'point':[1,1]},
                            {'id':'b','name':'B','room':0,'walls':[1,2],'distances':[1,1],'point':[2,2]}]}
        headers = {'Content-Type':'application/json','Origin':'http://'+self.host,'Cookie':'csrf='+app.TOKEN,'X-CSRF-Token':app.TOKEN}
        self.assertEqual(self.request('POST','/api/floorplan',json.dumps({'revision':0,'plan':plan}),headers)[0], 200)
        with patch.object(app.monitor, 'snapshot', return_value={'connected':True}), patch.object(app.monitor, 'observations') as obs:
            self.assertEqual(self.request('POST','/api/calibration/start',json.dumps({'room':0,'index':0,'height_cm':100}),headers)[0], 200)
            self.assertEqual(self.request('POST','/api/calibration/finish','{}',headers)[0], 400)
            with app.calibration_lock:
                app.calibration_session['started'] = time.monotonic()-31
                start = app.calibration_session['started']
            obs.return_value = [('a',start+1,1,-60),('a',start+2,2,-62),('b',start+1,1,-70),('b',start+2,2,-72)]
            self.assertEqual(self.request('POST','/api/calibration/finish','{}',headers)[0], 200)
            data = json.loads(self.request('GET','/api/calibration')[2])
            self.assertEqual(data['points'][0]['fingerprint']['a']['median'], -61)
            self.assertEqual(self.request('POST','/api/calibration/start',json.dumps({'room':0,'index':1,'height_cm':100}),headers)[0], 200)
            self.assertEqual(self.request('POST','/api/calibration/cancel','{}',headers)[0], 200)
            self.assertEqual(self.request('POST','/api/calibration/finish','{}',headers)[0], 400)
        self.assertEqual(self.request('POST','/api/calibration/start','{}',{})[0], 403)

    def test_publish_persists_and_escapes_history(self):
        with patch.object(app, 'publish') as publish:
            self.assertEqual(self.post(message='<script>alert(1)</script>')[0], 303)
            publish.assert_called_once_with('localization/test', '<script>alert(1)</script>')
        with patch.object(app, 'connect_mqtt', side_effect=OSError):
            body = self.request('GET', '/')[2]
        self.assertIn('&lt;script&gt;', body)
        self.assertNotIn('<script>', body)
        self.assertIn('Sent (QoS 0; not acknowledged)', body)

    def test_failure_is_recorded(self):
        with patch.object(app, 'publish', side_effect=OSError):
            self.assertEqual(self.post()[0], 303)
        with app.database() as db:
            self.assertIn('Failed', db.execute('select result from history').fetchone()[0])

    def test_rejects_cross_origin_bad_token_and_bad_topics(self):
        with patch.object(app, 'publish') as publish:
            self.assertEqual(self.post(origin='http://evil.example')[0], 403)
            self.assertEqual(self.post(token='wrong')[0], 403)
            for topic in ['other/test', 'localization/', 'localization/#', 'localization/+']:
                self.assertEqual(self.post(topic=topic)[0], 400)
            publish.assert_not_called()

    def test_mqtt_protocol_against_fake_broker(self):
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        (Path(self.temp.name) / 'config.json').write_text(json.dumps({'host': '127.0.0.1', 'port': listener.getsockname()[1], 'username': 'user', 'password': 'secret'}))
        captured = []
        def broker():
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(3)
                captured.append(conn.recv(1024))
                conn.sendall(b'\x20\x02\x00\x00')
                captured.append(conn.recv(1024))
        thread = threading.Thread(target=broker)
        thread.start()
        app.publish('localization/test', 'hello')
        thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertIn(b'MQTT', captured[0])
        self.assertIn(b'localization/testhello', captured[1])


if __name__ == '__main__':
    unittest.main()
