"""Local-only localization dashboard and MQTT test publisher."""
import html
from contextlib import contextmanager
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import struct
from urllib.parse import parse_qs, urlsplit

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
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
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
        status = escape(broker_status())
        body = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Localization</title><style>
        body{{font:16px system-ui,sans-serif;background:#f3f6fa;color:#1c293b;margin:0}}main{{max-width:960px;margin:auto;padding:24px}}section{{background:white;padding:20px;margin:16px 0;border-radius:12px;box-shadow:0 2px 8px #0001}}label{{display:block;margin:12px 0 4px}}input,textarea{{box-sizing:border-box;width:100%;padding:10px;border:1px solid #aab7c5;border-radius:6px;font:inherit}}button{{background:#2459b8;color:white;border:0;border-radius:6px;padding:10px 18px;margin-top:14px;font:inherit;cursor:pointer}}.table{{overflow-x:auto}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:9px;border-bottom:1px solid #ddd;vertical-align:top;white-space:pre-wrap;overflow-wrap:anywhere}}small{{color:#526174}}</style></head><body><main>
        <h1>Localization</h1><section><h2>System status</h2><p>Web application: running</p><p>MQTT: {status}</p><small>MQTT status is checked when this page loads.</small></section>
        <section><h2>Send an MQTT test message</h2><p>Only topics under <code>localization/</code> are permitted.</p><form method="post" action="/publish"><input type="hidden" name="csrf" value="{TOKEN}"><label for="topic">Topic</label><input id="topic" name="topic" value="localization/test" maxlength="256" required><label for="message">Message</label><textarea id="message" name="message" rows="4" maxlength="4096"></textarea><button type="submit">Send message</button></form><p><small>QoS 0: sent means written to the broker connection, not acknowledged by the broker or processed by Home Assistant.</small></p></section>
        <section><h2>Recent attempts</h2><p><small>Last 100 entries; times are UTC. Messages are stored without automatic expiry.</small></p><div class="table"><table><thead><tr><th>Time (UTC)</th><th>Topic</th><th>Message</th><th>Result</th></tr></thead><tbody>{entries}</tbody></table></div></section></main></body></html>'''
        self.respond(200, body, headers=[('Set-Cookie', f'csrf={TOKEN}; HttpOnly; SameSite=Strict; Path=/')])

    def do_POST(self):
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


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', 8000), Handler).serve_forever()
