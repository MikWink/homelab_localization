"""Live MQTT ESP observations; no measurement history is persisted."""
import json
from collections import deque
import logging
import select
import struct
import threading
import time

LOG = logging.getLogger(__name__)
STALE_SECONDS = 20
MAX_PACKET = 16384
MAX_DEVICES = 256


class Monitor:
    def __init__(self, connect, field, packet):
        self.connect, self.field, self.packet = connect, field, packet
        self.lock = threading.Lock()
        self.devices = {}
        self.connected = False
        self.samples = deque(maxlen=20000)

    def disconnect(self):
        with self.lock:
            self.connected = False
            self.samples.clear()
            # Retained status and measurements cannot establish current state after a gap.
            for device in self.devices.values():
                device.update(status='unknown', measurement=None, received=None)

    def update(self, topic, payload, retained=False):
        parts = topic.split('/')
        if (len(parts) != 3 or parts[0] != 'localization' or not parts[1]
                or len(parts[1].encode('utf-8')) > 128 or parts[2] not in ('status', 'measurement')):
            return
        name, kind = parts[1:]
        try:
            if kind == 'status':
                value = payload.decode('utf-8')
                if value not in ('online', 'offline'):
                    return
            else:
                # Retained measurements have no trustworthy observation timestamp.
                if retained:
                    return
                value = json.loads(payload)
                if not isinstance(value, dict) or type(value.get('phone_present')) is not bool:
                    return
                rssi = value.get('rssi')
                if value['phone_present']:
                    if type(rssi) is not int or not -127 <= rssi <= 0:
                        return
                elif rssi is not None:
                    return
                age, sample_id = value.get('sample_age_ms'), value.get('sample_id')
                if age is not None and (type(age) is not int or not 0 <= age <= 30000):
                    return
                if sample_id is not None and (type(sample_id) is not int or not 0 <= sample_id <= 4294967295):
                    return
        except (ValueError, UnicodeError, TypeError):
            return
        with self.lock:
            if name not in self.devices and len(self.devices) >= MAX_DEVICES:
                return
            device = self.devices.setdefault(name, {'status': 'unknown', 'measurement': None, 'received': None})
            if kind == 'status':
                device['status'] = value
                if value == 'offline':
                    device.update(measurement=None, received=None)
                    self.samples = deque((s for s in self.samples if s[0] != name), maxlen=20000)
            else:
                device['measurement'] = {'phone_present': value['phone_present'], 'rssi': rssi}
                device['received'] = time.monotonic()
                if not value['phone_present']:
                    self.samples = deque((s for s in self.samples if s[0] != name), maxlen=20000)
                if value['phone_present'] and age is not None and sample_id is not None and age <= 5000:
                    observed = device['received'] - age / 1000
                    self.samples.append((name, observed, sample_id, rssi))

    def observations(self, since):
        with self.lock:
            if not self.connected:
                return []
            return [(name, observed, sample_id, rssi) for name, observed, sample_id, rssi in self.samples
                    if observed >= since and self.devices.get(name, {}).get('status') != 'offline']

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            devices = []
            for name, device in sorted(self.devices.items()):
                age = max(0, int(now - device['received'])) if device['received'] is not None else None
                fresh = self.connected and device['status'] != 'offline' and age is not None and age < STALE_SECONDS
                devices.append({'name': name, 'status': device['status'] if self.connected else 'unknown',
                                'measurement': device['measurement'] if fresh else None, 'age_seconds': age})
            return {'connected': self.connected, 'devices': devices}

    def run(self):
        while True:
            try:
                with self.connect() as sock:
                    self.session(sock)
            except (OSError, ValueError, ConnectionError) as exc:
                LOG.warning('MQTT subscriber disconnected: %s', exc)
            finally:
                self.disconnect()
            time.sleep(5)

    def session(self, sock):
        sock.sendall(self.packet(0x82, b'\x00\x01' + self.field('localization/+/status') + b'\x00' +
                                 self.field('localization/+/measurement') + b'\x00'))
        sock.settimeout(None)
        buffer = bytearray()
        last_ping = time.monotonic()
        ping_sent = None
        subscribed = False
        subscribe_started = time.monotonic()
        while True:
            now = time.monotonic()
            if not subscribed and now - subscribe_started > 10:
                raise ConnectionError('MQTT subscription timeout')
            if ping_sent is not None and now - ping_sent > 10:
                raise ConnectionError('MQTT ping timeout')
            if ping_sent is None and now - last_ping >= 15:
                sock.sendall(b'\xc0\x00')
                ping_sent = last_ping = now
            ready, _, _ = select.select([sock], [], [], 1)
            if not ready:
                continue
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError('Broker closed connection')
            buffer.extend(chunk)
            while len(buffer) >= 2:
                remaining, multiplier, header_len = 0, 1, 1
                complete = False
                for i in range(1, min(len(buffer), 5)):
                    byte = buffer[i]
                    remaining += (byte & 127) * multiplier
                    header_len += 1
                    if not byte & 128:
                        complete = True
                        break
                    multiplier *= 128
                if not complete:
                    if len(buffer) >= 5:
                        raise ValueError('Invalid MQTT length')
                    break
                if remaining > MAX_PACKET:
                    raise ValueError('MQTT packet too large')
                if len(buffer) < header_len + remaining:
                    break
                kind = buffer[0]
                body = bytes(buffer[header_len:header_len + remaining])
                del buffer[:header_len + remaining]
                if kind == 0x90:
                    if body != b'\x00\x01\x00\x00':
                        raise ConnectionError('MQTT subscription rejected')
                    subscribed = True
                    with self.lock:
                        self.connected = True
                elif kind == 0xd0 and not body:
                    ping_sent = None
                elif kind >> 4 == 3:
                    if kind & 6 or len(body) < 2:
                        raise ValueError('Unsupported MQTT publish')
                    length = struct.unpack('!H', body[:2])[0]
                    if len(body) < 2 + length:
                        raise ValueError('Invalid MQTT topic')
                    try:
                        topic = body[2:2 + length].decode('utf-8')
                    except UnicodeError:
                        continue
                    self.update(topic, body[2 + length:], bool(kind & 1))
                else:
                    raise ValueError('Unexpected MQTT packet')
