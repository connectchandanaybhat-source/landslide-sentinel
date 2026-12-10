"""Who should see which alert.

An alert is either for the WHOLE DISTRICT, or for ONE PLACE and a radius around it (2, 5, 10 or 20 km).
A resident chooses the places they care about (for example Meppadi, 5 km). An alert is relevant to them when
the two circles touch: the alert's circle and the resident's circle. District-wide alerts reach everyone.
"""
from .places import BY_NAME, km

LEVELS = ("Info", "Moderate", "High", "Critical")
RADII = (2, 5, 10, 20)


def centre(a):
    """Latitude and longitude of an alert's centre (None for a district-wide alert)."""
    if not a.get("place"): return None
    if a.get("lat") is not None and a.get("lon") is not None: return a["lat"], a["lon"]
    p = BY_NAME.get(a["place"].lower()); return (p[1], p[2]) if p else None


def relevant(alert, subs):
    """(True/False, short reason shown to the resident). subs: list of dicts with place, lat, lon, radius_km."""
    c = centre(alert)
    if c is None: return True, "Whole district"
    best = None
    for s in subs:
        d = km(c[0], c[1], s["lat"], s["lon"])
        if d <= (alert.get("radius_km") or 5) + s["radius_km"] and (best is None or d < best[0]): best = (d, s["place"])
    if not best: return False, None
    return True, f"Your area: {best[1]}" if best[0] <= 0.5 else f"Near {best[1]}, about {best[0]:.0f} km away"


def level_ok(alert, min_level):
    return LEVELS.index(alert["level"]) >= LEVELS.index(min_level if min_level in LEVELS else "Info")
