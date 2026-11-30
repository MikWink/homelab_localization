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


def estimate(observations, points, ids):
    current = fingerprints(observations, ids)
    if len(current) < MIN_DEVICES:
        return {'status': 'unknown', 'reason': 'Zu wenige frische, unabhängige Messungen.'}
    matches = []
    for point in points:
        common = set(current) & set(point['fingerprint'])
        if len(common) < MIN_DEVICES:
            continue
        score = math.sqrt(sum((current[n]['median'] - point['fingerprint'][n]['median']) ** 2 for n in common) / len(common))
        # Missing devices are penalised rather than treated as an RSSI value.
        score += 4 * (len(set(current) | set(point['fingerprint'])) - len(common))
        matches.append((score, point))
    matches.sort(key=lambda v: v[0])
    if len({tuple(p['point']) for _, p in matches}) < 3 or matches[0][0] > 15:
        return {'status': 'unknown', 'reason': 'Zu wenige passende Kalibrierpunkte oder keine ausreichend ähnliche Messung.'}
    best = matches[0][0]
    plausible = [p for score, p in matches if score <= best + 3][:5]
    return {'status': 'estimated', 'point': matches[0][1]['point'], 'room': matches[0][1]['room'],
            'score_db': round(best, 1), 'candidates': [p['point'] for p in plausible],
            'devices': len(current), 'note': 'Experimentelle Ähnlichkeit, keine statistische Konfidenz.'}
