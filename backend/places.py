"""Named places (data/places.json) and small geography helpers shared by alerts, the map panel and the assistant.
To add a town or village, add one line to data/places.json. Positions are approximate (about 2 km)."""
import json, math, os

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "places.json")
PLACES = [(p["name"], p["lat"], p["lon"]) for p in json.load(open(PATH, encoding="utf-8"))]
BY_NAME = {n.lower(): (n, a, b) for n, a, b in PLACES}
COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


def km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def bearing_name(lat1, lon1, lat2, lon2):
    """Compass direction from point 1 to point 2."""
    y = math.sin(math.radians(lon2 - lon1)) * math.cos(math.radians(lat2))
    x = math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(math.radians(lon2 - lon1))
    return COMPASS[int(((math.degrees(math.atan2(y, x)) + 360) % 360 + 22.5) // 45) % 8]


def nearest(lat, lon):
    n, a, b = min(PLACES, key=lambda p: km(lat, lon, p[1], p[2]))
    return dict(name=n, km=round(km(lat, lon, a, b), 1), direction=bearing_name(a, b, lat, lon))


def describe(lat, lon):
    """Human name for a clicked spot: 'Near Meppadi' (within 3 km), otherwise distance and direction from the closest town."""
    n = nearest(lat, lon)
    if n["km"] <= 3:
        where = "at the town position" if n["km"] < 0.3 else f"about {n['km']} km {n['direction']} of the town position"
        return dict(name=f"Near {n['name']}", town=n["name"], detail=where)
    return dict(name=f"{n['km']} km {n['direction']} of {n['name']}", town=n["name"], detail="no mapped town closer than this")
