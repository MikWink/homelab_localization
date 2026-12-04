"""Local-only localization dashboard and MQTT test publisher."""
import html
from contextlib import contextmanager
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import struct
import threading
import time
from urllib.parse import parse_qs, urlsplit
import floorplan
import esp_monitor
import calibration
import proximity
import room

DATA_DIR = Path(os.environ.get('DATA_DIR', '/data'))
TOKEN = secrets.token_urlsafe(32)
MAX_BODY = 16384


@contextmanager
def database():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA_DIR / 'history.sqlite3', timeout=10)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, topic TEXT NOT NULL, message TEXT NOT NULL, result TEXT NOT NULL)')
        db.commit()
        yield db
    finally:
        db.close()


def config():
    try:
        settings = json.loads((DATA_DIR / 'config.json').read_text())
        if not isinstance(settings, dict):
            raise ValueError('Invalid MQTT configuration')
        host = settings['host']
        port = settings.get('port', 1883)
        username = settings['username']
        password = settings['password']
        if not isinstance(host, str) or not host or not isinstance(port, int) or not 1 <= port <= 65535 or not isinstance(username, str) or not isinstance(password, str):
            raise ValueError('Invalid MQTT configuration')
        return host, port, username, password
    except (OSError, KeyError, ValueError, TypeError):
        raise ValueError('MQTT is not configured or configuration is invalid') from None


def field(value):
    encoded = value.encode('utf-8')
    if len(encoded) > 65535 or b'\x00' in encoded:
        raise ValueError('Invalid MQTT field')
    return struct.pack('!H', len(encoded)) + encoded


def packet(kind, data):
    length = len(data)
    encoded = bytearray()
    while True:
        digit = length % 128
        length //= 128
        encoded.append(digit | (128 if length else 0))
        if not length:
            break
    return bytes([kind]) + encoded + data


def receive_exact(sock, size):
    result = b''
    while len(result) < size:
        chunk = sock.recv(size - len(result))
        if not chunk:
            raise ConnectionError('Broker closed connection')
        result += chunk
    return result


def connect_mqtt():
    host, port, username, password = config()
    sock = socket.create_connection((host, port), timeout=4)
    try:
        client_id = 'localization-' + secrets.token_hex(8)
        payload = field(client_id) + field(username) + field(password)
        sock.sendall(packet(0x10, field('MQTT') + bytes([4, 0xC2, 0, 30]) + payload))
        response = receive_exact(sock, 4)
        if response[:3] != b'\x20\x02\x00' or response[3] != 0:
            raise ConnectionError('Broker rejected MQTT connection')
        return sock
    except Exception:
        sock.close()
        raise


def broker_status():
    try:
        with connect_mqtt() as sock:
            sock.sendall(b'\xe0\x00')
        return 'Connected successfully'
    except (OSError, ValueError, ConnectionError):
        return 'Unavailable or not configured'


def publish(topic, message):
    with connect_mqtt() as sock:
        sock.sendall(packet(0x30, field(topic) + message.encode('utf-8')))
        sock.sendall(b'\xe0\x00')


monitor = esp_monitor.Monitor(connect_mqtt, field, packet)
calibration_lock = threading.Lock()
calibration_session = None


def calibration_state(db):
    db.execute('CREATE TABLE IF NOT EXISTS floorplan (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, data TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS calibration_points (plan_key TEXT NOT NULL, room INTEGER NOT NULL, x REAL NOT NULL, y REAL NOT NULL, height REAL NOT NULL, fingerprint TEXT NOT NULL, PRIMARY KEY(plan_key, room, x, y, height))')
    row = db.execute('SELECT data FROM floorplan WHERE id=1').fetchone()
    plan = json.loads(row[0]) if row else {'rooms': [], 'devices': []}
    key = calibration.plan_key(plan)
    rows = db.execute('SELECT room,x,y,height,fingerprint FROM calibration_points WHERE plan_key=?', (key,)).fetchall()
    points = [{'room': r, 'point': [x,y], 'height_cm': h, 'fingerprint': json.loads(f)} for r,x,y,h,f in rows]
    return plan, key, points


def area_config(db):
    db.execute('CREATE TABLE IF NOT EXISTS proximity_config (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, data TEXT NOT NULL)')
    row = db.execute('SELECT revision,data FROM proximity_config WHERE id=1').fetchone()
    return (row[0], json.loads(row[1])) if row else (0, [])


def proximity_state():
    with database() as db:
        revision, areas = area_config(db)
    now = time.monotonic()
    result = proximity.evaluate(areas, monitor.snapshot(), monitor.observations(now-proximity.FRESH_SECONDS), now)
    return {'revision': revision, **result}


def room_config(db):
    db.execute('CREATE TABLE IF NOT EXISTS room_config (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, data TEXT NOT NULL)')
    row = db.execute('SELECT revision,data FROM room_config WHERE id=1').fetchone()
    return (row[0], json.loads(row[1])) if row else (0, [])


def room_state():
    with database() as db:
        revision, devices = room_config(db)
    now = time.monotonic()
    result = room.evaluate(devices, monitor.snapshot(), monitor.observations(now-proximity.FRESH_SECONDS), now)
    return {'revision': revision, **result}


def publish_room(topic, _payload):
    with connect_mqtt() as sock:
        payload = room.payload(room_state()['position'])
        sock.sendall(packet(0x30, field(topic) + payload.encode('utf-8')))
        sock.sendall(b'\xe0\x00')
        return payload


def room_publisher_state():
    position = room_state()['position']
    return {'position': {'state': 'area' if position['state'] == 'room' else position['state'], 'area': position['room']}}


def publish_position(topic, _payload):
    # Re-evaluate after connection establishment, which may block for seconds.
    with connect_mqtt() as sock:
        payload = proximity.position_payload(proximity_state()['position'])
        sock.sendall(packet(0x30, field(topic) + payload.encode('utf-8')))
        sock.sendall(b'\xe0\x00')
        return payload


def escape(value):
    return html.escape(str(value), quote=True)


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, body, content_type='text/html; charset=utf-8', headers=()):
        body = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/signal.js':
            self.respond(200, (Path(__file__).parent / 'signal.js').read_text(), 'text/javascript; charset=utf-8')
            return
        if self.path == '/api/room':
            try:
                self.respond(200, json.dumps(room_state(), ensure_ascii=False), 'application/json; charset=utf-8')
            except (OSError, sqlite3.Error, ValueError):
                self.respond(503, 'Raumkonfiguration nicht verfügbar')
            return
        if self.path == '/room.js':
            self.respond(200, (Path(__file__).parent / 'room.js').read_text(), 'text/javascript; charset=utf-8')
            return
        if self.path == '/api/proximity':
            try:
                self.respond(200, json.dumps(proximity_state(), ensure_ascii=False), 'application/json; charset=utf-8')
            except (OSError, sqlite3.Error, ValueError):
                self.respond(503, 'Area configuration unavailable')
            return
        if self.path == '/proximity.js':
            self.respond(200, (Path(__file__).parent / 'proximity.js').read_text(), 'text/javascript; charset=utf-8')
            return
        if self.path == '/calibration.js':
            self.respond(200, (Path(__file__).parent / 'calibration.js').read_text(), 'text/javascript; charset=utf-8')
            return
        if self.path == '/api/calibration':
            try:
                with database() as db:
                    plan, key, points = calibration_state(db)
                ids = [d['id'] for d in plan.get('devices', [])]
                result = calibration.estimate(monitor.observations(time.monotonic()-20), points, ids, plan['rooms'])
                with calibration_lock:
                    session = dict(calibration_session) if calibration_session else None
                if session:
                    session['remaining'] = max(0, math.ceil(session['started']+30-time.monotonic()))
                self.respond(200, json.dumps({'rooms': plan['rooms'], 'grids': [calibration.grid(r) for r in plan['rooms']], 'points': points, 'estimate': result, 'session': session}, ensure_ascii=False), 'application/json; charset=utf-8')
            except (OSError, sqlite3.Error, ValueError):
                self.respond(503, 'Kalibrierung nicht verfügbar')
            return
        if self.path == '/api/esps':
            self.respond(200, json.dumps(monitor.snapshot(), ensure_ascii=False), 'application/json; charset=utf-8')
            return
        if self.path == '/esp_monitor.js':
            self.respond(200, (Path(__file__).parent / 'esp_monitor.js').read_text(), 'text/javascript; charset=utf-8')
            return
        if self.path == '/floorplan.js':
            self.respond(200, (Path(__file__).parent / 'floorplan.js').read_text(), 'text/javascript; charset=utf-8')
            return
        if self.path == '/api/floorplan':
            try:
                with database() as db:
                    db.execute('CREATE TABLE IF NOT EXISTS floorplan (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, data TEXT NOT NULL)')
                    row = db.execute('SELECT revision, data FROM floorplan WHERE id=1').fetchone()
                data = {'revision': row[0], 'plan': json.loads(row[1])} if row else {'revision': 0, 'plan': {'grid': 0.5, 'rooms': []}}
                self.respond(200, json.dumps(data), 'application/json')
            except (OSError, sqlite3.Error, ValueError):
                self.respond(503, 'Datenbank nicht verfügbar')
            return
        if self.path == '/health':
            try:
                with database() as db:
                    db.execute('SELECT 1').fetchone()
            except (OSError, sqlite3.Error):
                self.respond(503, 'database unavailable\n', 'text/plain; charset=utf-8')
                return
            self.respond(200, 'ok\n', 'text/plain; charset=utf-8')
            return
        if self.path != '/':
            self.send_error(404)
            return
        try:
            with database() as db:
                rows = db.execute('SELECT timestamp, topic, message, result FROM history ORDER BY id DESC LIMIT 100').fetchall()
        except (OSError, sqlite3.Error):
            self.respond(503, 'History database unavailable')
            return
        entries = ''.join('<tr>' + ''.join('<td>' + escape(value) + '</td>' for value in row) + '</tr>' for row in rows)
        mqtt_status = broker_status()
        status = escape(mqtt_status)
        mqtt_class = 'online' if mqtt_status == 'Connected successfully' else 'offline'
        body = f'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Localization</title><style>
        *{{box-sizing:border-box}}body{{font:15px system-ui,sans-serif;background:#090c14;color:#edf2ff;margin:0}}main{{max-width:1440px;margin:auto;padding:32px}}header{{display:flex;justify-content:space-between;align-items:center;gap:18px;margin-bottom:28px}}h1{{font-size:27px;margin:3px 0;letter-spacing:-1px}}h2{{font-size:17px;margin:0 0 8px}}p{{line-height:1.55}}.eyebrow{{font-size:11px;text-transform:uppercase;letter-spacing:.18em;color:#8b9fff;font-weight:700}}.muted,small{{color:#929eb5}}.layout{{display:grid;grid-template-columns:minmax(0,2fr) minmax(260px,1fr);gap:18px}}section{{background:#111827;border:1px solid #253047;border-radius:18px;padding:22px;box-shadow:0 12px 40px #0003}}.map{{height:390px;margin-top:20px;border:1px solid #27354b;border-radius:12px;display:grid;place-items:center;text-align:center;background-color:#0c1422;background-image:linear-gradient(#26344a55 1px,transparent 1px),linear-gradient(90deg,#26344a55 1px,transparent 1px);background-size:28px 28px}}.empty{{padding:20px;max-width:380px}}.icon{{font-size:30px;color:#8999ff}}.badge{{font-size:12px;border:1px solid #35415a;border-radius:99px;padding:7px 12px;color:#a6b4cc}}.status{{display:flex;align-items:center;gap:12px;padding:14px 0;border-bottom:1px solid #253047}}.status:last-child{{border:0}}.light{{width:10px;height:10px;border-radius:50%;background:#7c8798;flex-shrink:0}}.online{{background:#38e0a0;box-shadow:0 0 12px #38e0a0}}.offline{{background:#f46c79;box-shadow:0 0 12px #f46c79}}.unknown{{background:#8592a8}}.status span:last-child{{margin-left:auto;font-size:12px;color:#a6b4cc}}.stack{{display:grid;gap:18px;align-content:start}}details{{margin-top:18px;background:#111827;border:1px solid #253047;border-radius:18px;padding:20px}}summary{{cursor:pointer;font-weight:650}}label{{display:block;margin:12px 0 4px;color:#b7c3d7}}input,textarea{{width:100%;padding:10px;background:#0b1220;color:#fff;border:1px solid #34425c;border-radius:7px;font:inherit}}button{{background:#7585ff;color:#0a1020;font-weight:700;border:0;border-radius:8px;padding:10px 18px;margin-top:14px;cursor:pointer}}.table{{overflow-x:auto}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:9px;border-bottom:1px solid #253047;vertical-align:top;white-space:pre-wrap;overflow-wrap:anywhere}}code{{color:#a5b4ff}}@media(max-width:750px){{main{{padding:18px}}.layout{{grid-template-columns:1fr}}.map{{height:280px}}}}</style></head><body><main>
        <style>.signal-content{{flex:1;min-width:0}}.signal{{margin:8px 0;min-width:0}}.signal-label{{font-size:13px;font-weight:650;margin-bottom:6px}}.signal-track{{position:relative;height:14px;border-radius:7px;background:#28374d;overflow:hidden}}.signal-fill{{height:100%;border-radius:7px;position:absolute;left:0;top:0}}.signal-fill.good{{background:#43d99a}}.signal-fill.weak{{background:#f07580}}.signal-fill.neutral{{background:#8b9fff}}.signal-marker{{position:absolute;top:0;bottom:0;width:3px;background:white;transform:translateX(-50%);z-index:1;box-shadow:0 0 3px #000}}.signal-scale{{font-size:11px;color:#a6b4cc;margin-top:4px}}.icon-button{{flex:none;margin:0;padding:0;width:38px;height:38px;font-size:20px;line-height:1;background:#26354e;color:#edf2ff}}.icon-button:focus-visible{{outline:2px solid white;outline-offset:2px}}</style><script src="/signal.js" defer></script>
        <header><div><div class="eyebrow">Indoor Intelligence</div><h1>Localization</h1><span class="muted">Dein Raum. Dein Standort.</span></div><span class="badge">Vorbereitung</span></header>
        <div class="layout"><section id="proximity" data-token="{TOKEN}"><div class="eyebrow">Proximity</div><h2>Areas</h2><p id="position">Waiting for measurements…</p><div id="areas"></div><h2>Add area</h2><form id="area-form"><label for="area-name">Area name</label><input id="area-name" maxlength="80" required><label for="area-device">ESP MQTT name</label><input id="area-device" list="known-esps" required><datalist id="known-esps"></datalist><label for="area-threshold">RSSI threshold (dBm)</label><input id="area-threshold" type="number" min="-127" max="0" step="1" value="-65" required><button type="submit">Save area</button></form><p id="area-message" aria-live="polite"></p><small>Active when RSSI is at or above the threshold. Available sensors determine the position; unavailable areas remain unknown.</small><script src="/proximity.js" defer></script></section>
        <div class="stack"><section id="room" data-token="{TOKEN}"><div class="eyebrow">Raumerkennung</div><h2>Geschätzter Raum</h2><p id="room-position">Warte auf Messwerte …</p><div id="room-devices"></div><h2>ESP zuordnen</h2><form id="room-form"><label for="room-device">ESP MQTT-Name</label><input id="room-device" list="known-esps" required><label for="room-name">Raumname</label><input id="room-name" maxlength="80" required><label for="room-threshold">Mindest-RSSI (dBm)</label><input id="room-threshold" type="number" min="-127" max="0" step="1" value="-75" required><button type="submit">Zuordnung speichern</button></form><p id="room-message" aria-live="polite"></p><small>Das stärkste Signal oberhalb seiner Mindestschwelle bestimmt den Raum. Jeder konfigurierte Raum benötigt mindestens einen aktuellen Messwert.</small><script src="/room.js" defer></script></section><section><div class="eyebrow">Verbindung</div><h2>Systemstatus</h2><div class="status"><i class="light online"></i> Webapp <span>Aktiv</span></div><div class="status"><i class="light {mqtt_class}"></i> MQTT <span>{status}</span></div></section>
        <section><div class="eyebrow">Sensoren</div><h2>ESP32</h2><small id="esp-connection">MQTT-Empfang wird geprüft …</small><div id="esp-list"><p class="muted">Keine Daten</p></div><script src="/esp_monitor.js" defer></script></section></div></div>
        <details><summary>MQTT-Testnachricht senden</summary><p class="muted">Nur Topics unter <code>localization/</code> sind erlaubt.</p><form method="post" action="/publish"><input type="hidden" name="csrf" value="{TOKEN}"><label for="topic">Topic</label><input id="topic" name="topic" value="localization/test" maxlength="256" required><label for="message">Nachricht</label><textarea id="message" name="message" rows="4" maxlength="4096"></textarea><button type="submit">Nachricht senden</button></form><p><small>QoS 0: Das Senden bestätigt weder die Annahme durch den Broker noch die Verarbeitung durch Home Assistant.</small></p></details>
        <details><summary>Letzte Sendeversuche</summary><p><small>Letzte 100 Einträge; Zeiten in UTC. Nachrichten werden ohne automatisches Ablaufdatum gespeichert.</small></p><div class="table"><table><thead><tr><th>Zeit (UTC)</th><th>Topic</th><th>Nachricht</th><th>Ergebnis</th></tr></thead><tbody>{entries}</tbody></table></div></details></main></body></html>'''
        self.respond(200, body, headers=[('Set-Cookie', f'csrf={TOKEN}; HttpOnly; SameSite=Strict; Path=/')])

    def do_POST(self):
        if self.path == '/api/room':
            self.save_room()
            return
        if self.path == '/api/proximity':
            self.save_areas()
            return
        if self.path in ('/api/calibration/start', '/api/calibration/finish', '/api/calibration/cancel'):
            self.calibration_action()
            return
        if self.path == '/api/floorplan':
            self.save_floorplan()
            return
        if self.path != '/publish':
            self.send_error(404)
            return
        origin = self.headers.get('Origin')
        host = self.headers.get('Host', '')
        if not origin or urlsplit(origin).netloc != host or urlsplit(origin).scheme not in ('http', 'https') or self.headers.get('Content-Type', '').split(';')[0] != 'application/x-www-form-urlencoded':
            self.send_error(403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0 or length > MAX_BODY:
                raise ValueError()
            values = parse_qs(self.rfile.read(length).decode('utf-8'), keep_blank_values=True, max_num_fields=10)
            cookie = SimpleCookie(self.headers.get('Cookie', ''))
            token = values.get('csrf', [''])[0]
            if not cookie.get('csrf') or not secrets.compare_digest(cookie['csrf'].value, TOKEN) or not secrets.compare_digest(token, TOKEN):
                self.send_error(403)
                return
            topic = values['topic'][0]
            message = values['message'][0]
            if not topic.startswith('localization/') or len(topic) <= len('localization/') or len(topic.encode()) > 256 or any(c in topic for c in ('+', '#', '\x00')) or len(message.encode()) > 4096:
                raise ValueError()
        except (ValueError, UnicodeError, KeyError):
            self.send_error(400, 'Invalid input')
            return
        try:
            with database() as db:
                cursor = db.execute('INSERT INTO history (topic, message, result) VALUES (?, ?, ?)', (topic, message, 'Pending'))
                db.commit()
                try:
                    publish(topic, message)
                    result = 'Sent (QoS 0; not acknowledged)'
                except (OSError, ValueError, ConnectionError):
                    result = 'Failed to send; delivery may be uncertain'
                db.execute('UPDATE history SET result = ? WHERE id = ?', (result, cursor.lastrowid))
                db.commit()
        except (OSError, sqlite3.Error):
            self.respond(503, 'History database unavailable; check history before retrying.')
            return
        self.respond(303, '', headers=[('Location', '/')])

    def save_room(self):
        origin = urlsplit(self.headers.get('Origin', ''))
        cookie = SimpleCookie(self.headers.get('Cookie', ''))
        if (origin.scheme not in ('http', 'https') or origin.netloc != self.headers.get('Host', '') or
                not cookie.get('csrf') or not secrets.compare_digest(cookie['csrf'].value, TOKEN) or
                not secrets.compare_digest(self.headers.get('X-CSRF-Token', ''), TOKEN) or
                self.headers.get('Content-Type', '').split(';')[0] != 'application/json'):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= MAX_BODY:
                raise ValueError('Ungültige Anfragegröße')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or set(data) != {'revision', 'devices'} or type(data['revision']) is not int:
                raise ValueError('Ungültige Anfrage')
            devices = room.validate(data['devices'])
            with database() as db:
                room_config(db)
                db.execute('BEGIN IMMEDIATE')
                revision, _ = room_config(db)
                if revision != data['revision']:
                    self.respond(409, 'Konfiguration geändert. Bitte neu laden.')
                    return
                db.execute('INSERT OR REPLACE INTO room_config VALUES (1, ?, ?)', (revision+1, json.dumps(devices, ensure_ascii=False)))
                db.commit()
            self.respond(200, json.dumps({'revision': revision+1}), 'application/json')
        except (ValueError, UnicodeError) as exc:
            self.respond(400, str(exc), 'text/plain; charset=utf-8')
        except (OSError, sqlite3.Error):
            self.respond(503, 'Raumkonfiguration nicht verfügbar')

    def save_areas(self):
        origin = urlsplit(self.headers.get('Origin', ''))
        cookie = SimpleCookie(self.headers.get('Cookie', ''))
        if (origin.scheme not in ('http', 'https') or origin.netloc != self.headers.get('Host', '') or
                not cookie.get('csrf') or not secrets.compare_digest(cookie['csrf'].value, TOKEN) or
                not secrets.compare_digest(self.headers.get('X-CSRF-Token', ''), TOKEN) or
                self.headers.get('Content-Type', '').split(';')[0] != 'application/json'):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 16384:
                raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or set(data) != {'revision', 'areas'} or type(data['revision']) is not int:
                raise ValueError('Invalid request')
            areas = proximity.validate(data['areas'])
            with database() as db:
                area_config(db)
                db.execute('BEGIN IMMEDIATE')
                revision, _ = area_config(db)
                if revision != data['revision']:
                    self.respond(409, 'Configuration changed. Reload and try again.')
                    return
                db.execute('INSERT OR REPLACE INTO proximity_config VALUES (1, ?, ?)', (revision+1, json.dumps(areas, ensure_ascii=False)))
                db.commit()
            self.respond(200, json.dumps({'revision':revision+1}), 'application/json')
        except (ValueError, UnicodeError) as exc:
            self.respond(400, str(exc), 'text/plain; charset=utf-8')
        except (OSError, sqlite3.Error):
            self.respond(503, 'Area configuration unavailable')

    def calibration_action(self):
        global calibration_session
        origin = urlsplit(self.headers.get('Origin', ''))
        cookie = SimpleCookie(self.headers.get('Cookie', ''))
        if (origin.scheme not in ('http', 'https') or origin.netloc != self.headers.get('Host', '') or
                not cookie.get('csrf') or not secrets.compare_digest(cookie['csrf'].value, TOKEN) or
                not secrets.compare_digest(self.headers.get('X-CSRF-Token', ''), TOKEN) or
                self.headers.get('Content-Type', '').split(';')[0] != 'application/json'):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 2048:
                raise ValueError('Ungültige Anfrage')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('Ungültige Anfrage')
            with calibration_lock:
                if self.path.endswith('/cancel'):
                    calibration_session = None
                    self.respond(200, '{}', 'application/json')
                    return
                with database() as db:
                    plan, key, _ = calibration_state(db)
                    ids = [d['id'] for d in plan.get('devices', [])]
                    if self.path.endswith('/start'):
                        if calibration_session and time.monotonic() - calibration_session['started'] < 120:
                            raise ValueError('Eine Messung läuft bereits.')
                        room, index, height = data.get('room'), data.get('index'), data.get('height_cm')
                        if type(room) is not int or not 0 <= room < len(plan['rooms']) or type(index) is not int:
                            raise ValueError('Ungültiger Raum oder Messpunkt.')
                        grid = calibration.grid(plan['rooms'][room])
                        if not 0 <= index < len(grid) or type(height) not in (int, float) or not 0 <= height <= 300:
                            raise ValueError('Ungültiger Messpunkt oder Höhe.')
                        if len(ids) < calibration.MIN_DEVICES or not monitor.snapshot()['connected']:
                            raise ValueError('Mindestens zwei platzierte ESPs und eine MQTT-Verbindung werden benötigt.')
                        calibration_session = {'room': room, 'point': grid[index]['point'], 'height_cm': height,
                                               'started': time.monotonic(), 'key': key}
                        self.respond(200, '{}', 'application/json')
                        return
                    session = calibration_session
                    if not session or session['key'] != key:
                        calibration_session = None
                        raise ValueError('Messung fehlt oder der Grundriss wurde geändert.')
                    if time.monotonic() - session['started'] < 30:
                        raise ValueError('Die Messung läuft noch.')
                    if time.monotonic() - session['started'] > 120:
                        calibration_session = None
                        raise ValueError('Messung abgelaufen; bitte erneut starten.')
                    observations = [o for o in monitor.observations(session['started']) if o[1] <= session['started'] + 30]
                    fingerprint = calibration.fingerprints(observations, ids)
                    calibration_session = None
                    if len(fingerprint) < calibration.MIN_DEVICES:
                        raise ValueError('Zu wenige frische BLE-Sichtungen. Prüfe die ESP-Firmware und wiederhole die Messung.')
                    db.execute('INSERT OR REPLACE INTO calibration_points VALUES (?,?,?,?,?,?)',
                               (key, session['room'], *session['point'], session['height_cm'], json.dumps(fingerprint)))
                    db.commit()
                    self.respond(200, json.dumps({'fingerprint': fingerprint}), 'application/json')
        except (ValueError, UnicodeError, KeyError) as exc:
            self.respond(400, str(exc), 'text/plain; charset=utf-8')
        except (OSError, sqlite3.Error):
            self.respond(503, 'Kalibrierung nicht verfügbar')

    def save_floorplan(self):
        origin = self.headers.get('Origin', '')
        parsed = urlsplit(origin)
        cookie = SimpleCookie(self.headers.get('Cookie', ''))
        if (parsed.scheme not in ('http', 'https') or parsed.netloc != self.headers.get('Host', '')
                or not cookie.get('csrf') or not secrets.compare_digest(cookie['csrf'].value, TOKEN)
                or not secrets.compare_digest(self.headers.get('X-CSRF-Token', ''), TOKEN)
                or self.headers.get('Content-Type', '').split(';')[0] != 'application/json'):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 65536:
                raise ValueError('Anfrage zu groß oder leer')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or set(data) != {'revision', 'plan'} or type(data['revision']) is not int:
                raise ValueError('Ungültige Anfrage')
            plan = floorplan.validate(data['plan'])
            with database() as db:
                db.execute('CREATE TABLE IF NOT EXISTS floorplan (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, data TEXT NOT NULL)')
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT revision FROM floorplan WHERE id=1').fetchone()
                current = row[0] if row else 0
                if current != data['revision']:
                    self.respond(409, 'Der Grundriss wurde inzwischen geändert. Bitte neu laden.')
                    return
                db.execute('INSERT OR REPLACE INTO floorplan (id, revision, data) VALUES (1, ?, ?)', (current + 1, json.dumps(plan)))
                db.commit()
            self.respond(200, json.dumps({'revision': current + 1}), 'application/json')
        except (ValueError, UnicodeError, KeyError) as exc:
            self.respond(400, str(exc), 'text/plain; charset=utf-8')
        except (OSError, sqlite3.Error):
            self.respond(503, 'Datenbank nicht verfügbar')


if __name__ == '__main__':
    threading.Thread(target=monitor.run, daemon=True, name='mqtt-subscriber').start()
    threading.Thread(target=proximity.Publisher(proximity_state, publish_position).run, daemon=True, name='proximity-publisher').start()
    room_sender = proximity.Publisher(room_publisher_state, lambda _topic, value: publish_room(room.TOPIC, value))
    threading.Thread(target=room_sender.run, daemon=True, name='room-publisher').start()
    ThreadingHTTPServer(('0.0.0.0', 8000), Handler).serve_forever()
