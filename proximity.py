"""Threshold-based proximity, with explicit unknown and overlap states."""
import json
import logging
import time

TOPIC = 'localization/position'
FRESH_SECONDS = 15
HEARTBEAT_SECONDS = 10
LOG = logging.getLogger(__name__)


def validate(areas):
    if not isinstance(areas, list) or len(areas) > 32:
        raise ValueError('At most 32 areas are supported.')
    names, devices = set(), set()
    for item in areas:
        if not isinstance(item, dict) or set(item) != {'name', 'device', 'threshold'}:
            raise ValueError('Invalid area configuration.')
        name, device, threshold = item['name'], item['device'], item['threshold']
        if (not isinstance(name, str) or not name.strip() or name != name.strip() or len(name) > 80
                or not isinstance(device, str) or not device.strip() or device != device.strip()
                or len(device.encode('utf-8')) > 128 or any(c in device for c in '/+#\x00')
                or type(threshold) is not int or not -127 <= threshold <= 0):
            raise ValueError('Use a name, MQTT device ID and RSSI threshold between -127 and 0 dBm.')
        if name in names or device in devices:
            raise ValueError('Each area name and ESP must be unique.')
        names.add(name); devices.add(device)
    return areas


def evaluate(areas, snapshot, observations, now):
    latest = {}
    for name, observed, sample_id, rssi in observations:
        if 0 <= now-observed < FRESH_SECONDS and (name not in latest or observed > latest[name][0]):
            latest[name] = (observed, rssi)
    states = {d['name']: d for d in snapshot['devices']}
    results = []
    for area in areas:
        device = states.get(area['device'])
        sample = latest.get(area['device'])
        if not snapshot['connected'] or not device or device['status'] != 'online' or not sample:
            state, rssi = 'unknown', None
        else:
            rssi = sample[1]
            state = 'active' if rssi >= area['threshold'] else 'inactive'
        results.append({**area, 'state': state, 'rssi': rssi})
    active = [item['name'] for item in results if item['state'] == 'active']
    if len(active) > 1:
        position = {'state':'ambiguous', 'area':None, 'areas':active}
    elif any(item['state'] == 'unknown' for item in results) or not results:
        position = {'state':'unknown', 'area':None, 'areas':active}
    elif active:
        position = {'state':'area', 'area':active[0], 'areas':active}
    else:
        position = {'state':'none', 'area':None, 'areas':[]}
    return {'position': position, 'areas': results}


class Publisher:
    def __init__(self, get_state, publish):
        self.get_state, self.publish = get_state, publish
        self.last_payload = None
        self.last_sent = 0

    def tick(self, now):
        state = self.get_state()['position']
        payload = json.dumps(state, ensure_ascii=False, separators=(',', ':'))
        if payload != self.last_payload or now - self.last_sent >= HEARTBEAT_SECONDS:
            sent = self.publish(TOPIC, payload)
            self.last_payload, self.last_sent = sent if isinstance(sent, str) else payload, now

    def run(self):
        while True:
            try:
                self.tick(time.monotonic())
            except Exception:
                LOG.exception('Unable to publish proximity state')
            time.sleep(1)
