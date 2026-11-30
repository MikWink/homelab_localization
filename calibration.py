"""Calibration grid and conservative nearest-fingerprint estimates."""
import hashlib
import json
import math
import statistics
import floorplan

MIN_DEVICES = 2
MIN_SAMPLES = 2


def plan_key(plan):
    relevant = {'rooms': plan['rooms'], 'devices': plan.get('devices', [])}
    return hashlib.sha256(json.dumps(relevant, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def grid(room, spacing=1.0):
    points = room['points']
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    result = []
    x = min(xs) + spacing / 2
    while x < max(xs) and len(result) < 200:
        y = min(ys) + spacing / 2
        while y < max(ys) and len(result) < 200:
            if floorplan.inside(points, x, y):
                walls = []
                for axis in (0, 1):
                    candidates = []
                    for a, b in zip(points, points[1:] + points[:1]):
                        if a[axis] == b[axis] and min(a[1-axis], b[1-axis]) <= (y, x)[axis] <= max(a[1-axis], b[1-axis]):
                            coordinate = (x, y)[axis]
                            candidates.append((abs(coordinate-a[axis]), a[axis]))
                    walls.append(min(candidates) if candidates else None)
                if all(walls) and all(w[0] >= .15 for w in walls):
                    result.append({'point': [round(x, 4), round(y, 4)], 'walls': [
                        {'distance_cm': round(w[0]*100, 1), 'direction': ('links' if w[1]<x else 'rechts') if i == 0 else ('oben' if w[1]<y else 'unten')}
                        for i, w in enumerate(walls)]})
            y += spacing
        x += spacing
    return result


def fingerprints(observations, ids):
    samples = {name: {} for name in ids}
    for name, observed, sample_id, rssi in observations:
        if name in samples:
            samples[name][sample_id] = (observed, rssi)
    return {name: {'median': statistics.median(item[1] for item in values.values()), 'count': len(values)}
            for name, values in samples.items() if len(values) >= MIN_SAMPLES}


def estimate(observations, points, ids, rooms):
    """Interpolate RSSI across each room on a bounded grid; scores are heuristic."""
    current = fingerprints(observations, ids)
    if len(current) < MIN_DEVICES:
        return {'status': 'unknown', 'reason': 'Zu wenige frische, unabhängige Messungen.'}
    candidates = []
    for room_index, room in enumerate(rooms):
        refs = [p for p in points if p['room'] == room_index and len(set(current) & set(p['fingerprint'])) >= MIN_DEVICES]
        if len({tuple(p['point']) for p in refs}) < 3:
            continue
        polygon = room['points']
        xs, ys = [p[0] for p in polygon], [p[1] for p in polygon]
        width, height = max(xs)-min(xs), max(ys)-min(ys)
        # Cap per-room CPU and response size even for unusually large imported plans.
        step = max(.2, math.sqrt(width * height / 2500))
        nx, ny = max(1, math.ceil(width/step)), max(1, math.ceil(height/step))
        for ix in range(nx):
            x = min(xs) + (ix + .5) * width / nx
            for iy in range(ny):
                y = min(ys) + (iy + .5) * height / ny
                if not floorplan.inside(polygon, x, y):
                    continue
                predicted = {}
                for name in current:
                    weighted, weights = 0, 0
                    for ref in refs:
                        if name not in ref['fingerprint']:
                            continue
                        dx, dy = x-ref['point'][0], y-ref['point'][1]
                        weight = 1 / (dx*dx + dy*dy + .04)
                        weighted += weight * ref['fingerprint'][name]['median']
                        weights += weight
                    if weights:
                        predicted[name] = weighted / weights
                common = set(current) & set(predicted)
                if len(common) < MIN_DEVICES:
                    continue
                score = math.sqrt(sum((current[n]['median']-predicted[n])**2 for n in common)/len(common))
                score += 4 * (len(current)-len(common))
                candidates.append((score, room_index, x, y))
    if not candidates:
        return {'status':'unknown', 'reason':'Zu wenige passende Kalibrierpunkte in einem Raum.'}
    candidates.sort()
    best, room_index, x, y = candidates[0]
    if best > 15:
        return {'status':'unknown', 'reason':'Keine ausreichend ähnliche Messung.'}
    return {'status':'estimated', 'point':[round(x, 3), round(y, 3)], 'room':room_index,
            'score_db':round(best, 1), 'devices':len(current),
            'note':'Interpolierte experimentelle Schätzung; keine statistische Konfidenz.'}
