"""Room estimates based on the strongest eligible ESP signal."""
import proximity

TOPIC = 'localization/room'


def validate(devices):
    if not isinstance(devices, list) or len(devices) > 32:
        raise ValueError('Höchstens 32 ESPs sind erlaubt.')
    seen = set()
    for item in devices:
        if not isinstance(item, dict) or set(item) != {'device', 'room', 'threshold'}:
            raise ValueError('Ungültige Raumkonfiguration.')
        device, room, threshold = item['device'], item['room'], item['threshold']
        if (not isinstance(device, str) or not device.strip() or device != device.strip()
                or len(device.encode('utf-8')) > 128 or any(c in device for c in '/+#\x00')
                or not isinstance(room, str) or not room.strip() or room != room.strip()
                or len(room) > 80 or room.lower() in ('none', 'unknown')
                or any(ord(c) < 32 for c in room)
                or type(threshold) is not int or not -127 <= threshold <= 0):
            raise ValueError('ESP, Raumname und Mindest-RSSI zwischen -127 und 0 dBm prüfen; none und unknown sind reserviert.')
        if device in seen:
            raise ValueError('Jeder ESP darf nur einmal zugeordnet werden.')
        seen.add(device)
    return devices


def evaluate(devices, snapshot, observations, now):
    latest = {}
    for name, observed, sample_id, rssi in observations:
        if 0 <= now - observed < proximity.FRESH_SECONDS and (name not in latest or observed > latest[name][0]):
            latest[name] = (observed, rssi)
    statuses = {d['name']: d['status'] for d in snapshot['devices']}
    results = []
    for item in devices:
        sample = latest.get(item['device'])
        if not snapshot['connected'] or statuses.get(item['device']) != 'online' or not sample:
            state, rssi = 'unknown', None
        else:
            rssi = sample[1]
            state = 'eligible' if rssi >= item['threshold'] else 'weak'
        results.append({**item, 'state': state, 'rssi': rssi})
    eligible = [item for item in results if item['state'] == 'eligible']
    configured_rooms = {item['room'] for item in results}
    available_rooms = {item['room'] for item in results if item['state'] != 'unknown'}
    if not configured_rooms or configured_rooms != available_rooms:
        position = {'state': 'unknown', 'room': None}
    elif not eligible:
        position = {'state': 'none', 'room': None}
    else:
        strongest = max(item['rssi'] for item in eligible)
        winners = {item['room'] for item in eligible if item['rssi'] == strongest}
        position = ({'state': 'room', 'room': next(iter(winners))} if len(winners) == 1
                    else {'state': 'unknown', 'room': None})
    return {'position': position, 'devices': results}


def payload(position):
    return position['room'] if position['state'] == 'room' else position['state']