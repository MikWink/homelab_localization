"""Validation for bounded orthogonal room polygons in metre coordinates."""
import math


def inside(poly, x, y):
    hit = False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > y) != (b[1] > y):
            crossing = a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if x < crossing:
                hit = not hit
    return hit


def validate(plan):
    if not isinstance(plan, dict) or set(plan) not in ({'grid', 'rooms'}, {'grid', 'rooms', 'devices'}):
        raise ValueError('Ungültiger Grundriss')
    grid, rooms = plan['grid'], plan['rooms']
    if isinstance(grid, bool) or not isinstance(grid, (int, float)) or not math.isfinite(grid) or not 0.1 <= grid <= 5:
        raise ValueError('Rasterweite muss zwischen 0,1 und 5 Metern liegen')
    if not isinstance(rooms, list) or len(rooms) > 30:
        raise ValueError('Höchstens 30 Räume sind erlaubt')
    polygons = []
    for room in rooms:
        if not isinstance(room, dict) or set(room) != {'name', 'points'} or not isinstance(room['name'], str) or not room['name'].strip() or len(room['name']) > 80:
            raise ValueError('Raum benötigt einen Namen (maximal 80 Zeichen)')
        points = room['points']
        if not isinstance(points, list) or not 4 <= len(points) <= 40:
            raise ValueError('Ein Raum benötigt 4 bis 40 Ecken')
        for point in points:
            if not isinstance(point, list) or len(point) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 100 for v in point):
                raise ValueError('Koordinaten müssen zwischen 0 und 100 Metern liegen')
        edges = list(zip(points, points[1:] + points[:1]))
        for a, b in edges:
            if (a[0] == b[0]) == (a[1] == b[1]):
                raise ValueError('Wände müssen waagerecht oder senkrecht und länger als null sein')
        # Non-adjacent edges must not touch or intersect, including collinear overlap.
        def intersects(a, b, c, d):
            return (max(min(a[0], b[0]), min(c[0], d[0])) <= min(max(a[0], b[0]), max(c[0], d[0])) and
                    max(min(a[1], b[1]), min(c[1], d[1])) <= min(max(a[1], b[1]), max(c[1], d[1])))
        for i, (a, b) in enumerate(edges):
            for j in range(i + 1, len(edges)):
                c, d = edges[j]
                if j == i + 1 or (i == 0 and j == len(edges) - 1):
                    first, middle, last = (a, b, d) if j == i + 1 else (c, d, b)
                    if (first[0] == middle[0] == last[0] or first[1] == middle[1] == last[1]) and not (min(first[0], last[0]) <= middle[0] <= max(first[0], last[0]) and min(first[1], last[1]) <= middle[1] <= max(first[1], last[1])):
                        raise ValueError('Eine Wand darf nicht zurücklaufen')
                elif intersects(a, b, c, d):
                    raise ValueError('Raumwände dürfen sich nicht selbst schneiden oder berühren')
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in edges)
        if area == 0:
            raise ValueError('Raumfläche darf nicht leer sein')
        polygons.append(points)
    # Testing open cells induced by all polygon coordinates detects positive-area overlap.
    for i, a in enumerate(polygons):
        for b in polygons[i + 1:]:
            xs = sorted({p[0] for p in a + b})
            ys = sorted({p[1] for p in a + b})
            for x1, x2 in zip(xs, xs[1:]):
                for y1, y2 in zip(ys, ys[1:]):
                    if inside(a, (x1+x2)/2, (y1+y2)/2) and inside(b, (x1+x2)/2, (y1+y2)/2):
                        raise ValueError('Räume dürfen sich nicht überlappen')
    devices = plan.get('devices', [])
    if not isinstance(devices, list) or len(devices) > 256:
        raise ValueError('Höchstens 256 ESPs sind erlaubt')
    ids = set()
    for device in devices:
        if not isinstance(device, dict) or set(device) != {'id', 'name', 'room', 'walls', 'distances', 'point'}:
            raise ValueError('Ungültige ESP-Platzierung')
        device_id, name, room = device['id'], device['name'], device['room']
        if (not isinstance(device_id, str) or not device_id.strip() or len(device_id.encode('utf-8')) > 128
                or any(c in device_id for c in '/+#\x00') or device_id in ids
                or not isinstance(name, str) or not name.strip() or len(name) > 80
                or type(room) is not int or not 0 <= room < len(rooms)):
            raise ValueError('Ungültiger oder doppelter ESP-Name oder Raum')
        ids.add(device_id)
        walls, distances, point = device['walls'], device['distances'], device['point']
        poly = rooms[room]['points']
        if (not isinstance(walls, list) or len(walls) != 2 or
                any(type(i) is not int or not 0 <= i < len(poly) for i in walls) or
                not isinstance(distances, list) or len(distances) != 2 or
                not isinstance(point, list) or len(point) != 2 or
                any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 or v > 100 for v in distances + point)):
            raise ValueError('Ungültige ESP-Wände oder Abstände')
        x, y = point
        if not inside(poly, x, y):
            raise ValueError('ESP muss innerhalb des Raums liegen')
        for axis, index in enumerate(walls):
            a, b = poly[index], poly[(index + 1) % len(poly)]
            # First wall is vertical (x distance), second horizontal (y distance).
            if a[axis] != b[axis] or not min(a[1-axis], b[1-axis]) <= point[1-axis] <= max(a[1-axis], b[1-axis]):
                raise ValueError('ESP-Wand liegt nicht gegenüber der Position')
            if not math.isclose(abs(point[axis] - a[axis]), distances[axis], abs_tol=1e-6):
                raise ValueError('ESP-Abstand stimmt nicht mit der Position überein')
            for c, d in zip(poly, poly[1:] + poly[:1]):
                if c[axis] == d[axis] and min(c[1-axis], d[1-axis]) <= point[1-axis] <= max(c[1-axis], d[1-axis]):
                    if abs(point[axis] - c[axis]) + 1e-6 < distances[axis]:
                        raise ValueError('ESP-Wände müssen die jeweils nächsten Wände sein')
    return plan
