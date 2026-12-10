"""Demonstration data, so every page has something to show without internet or a real monsoon.

What it adds (all marked DEMO, none of it measured or official):
  * five alerts at different levels and places (one closed), a few already confirmed by the demo resident
  * a short history of published rainfall (three days, ending today)
  * one automatic rainfall reading with 15 days, six weather points and a 3-day outlook (used while the weather service
    cannot be reached; a real reading replaces it as soon as one arrives)
  * the demo resident follows Meppadi and Chooralmala
  * an authority request that is still WAITING for the administrator (kalpetta_office / office123), so the approval can be shown
  * some earlier entries in the administrator's activity log (logins, a published rainfall, alerts, an approval)
It is added by itself the first time the app starts on an empty database, and refreshed on later starts so the readings are
never old. Turn it off with SENTINEL_DEMO=0, add or remove it by hand with:  python manage.py demo   /   python manage.py demo-clear
"""
import json, os
from datetime import datetime, timedelta, timezone
from . import store
from .places import BY_NAME

TAG = "[DEMO] "
DEMO_BY = "authority (demo)"
DEMO_SOURCE = "DEMO data (not real measurements)"
LIVE_POINTS = [("Kalpetta", 11.6085, 76.0830, 1.0), ("Mananthavady", 11.8014, 76.0044, 0.7), ("Sulthan Bathery", 11.6652, 76.2569, 0.6),
               ("Meppadi", 11.5500, 76.1333, 1.55), ("Vythiri", 11.5583, 76.0333, 1.3), ("Panamaram", 11.7300, 76.0770, 0.8)]
BASE_DAILY = [6, 10, 4, 0, 3, 14, 22, 30, 19, 38, 52, 44, 33, 58, 41]   # mm per day, oldest first, ending yesterday
OUTLOOK = [34, 46, 22]
PUBLISHED = [(2, 10, 38, 120, 280), (1, 22, 70, 150, 300), (0, 38, 105, 190, 330)]   # (days ago, 1d, 3d, 7d, 15d)


def enabled():
    return os.environ.get("SENTINEL_DEMO", "1") != "0"


def _iso(dt):
    return dt.isoformat(timespec="seconds")


PENDING_USER = ("kalpetta_office", "office123", "authority", "Kalpetta Taluk Office, disaster management cell")


def _ensure_users():
    if not store.username_taken(PENDING_USER[0]):
        store.add_user(PENDING_USER[0], PENDING_USER[1], PENDING_USER[2], status="pending", note=PENDING_USER[3])


def _is_seeded(c):
    return bool(c.execute("select 1 from audit where action='demo_seed'").fetchone())


def _add_obs(rain):
    today = datetime.now().date(); days = [today - timedelta(days=15 - i) for i in range(15)]
    daily = [dict(date=d.isoformat(), mm=round(sum(BASE_DAILY[i] * m for _, _, _, m in LIVE_POINTS) / len(LIVE_POINTS), 1)) for i, d in enumerate(days)]
    stations = []
    for name, la, lo, m in LIVE_POINTS:
        v = [BASE_DAILY[i] * m for i in range(15)]; t = {f"r{w}": round(sum(v[-w:]), 1) for w in (1, 3, 7, 15)}
        stations.append(dict(name=name, lat=la, lon=lo, totals=t, state=rain.evaluate({w: t[f"r{w}"] for w in (1, 3, 7, 15)})["state"]))
    totals = {f"r{w}": round(sum(x["mm"] for x in daily[-w:]), 1) for w in (1, 3, 7, 15)}
    outlook = [dict(date=(today + timedelta(days=i)).isoformat(), mm=float(v)) for i, v in enumerate(OUTLOOK)]
    store.save_obs(days[-1].isoformat(), totals, daily, stations, outlook, DEMO_SOURCE)


def _add_published():
    today = datetime.now(timezone.utc); c = store.db()
    for ago, r1, r3, r7, r15 in PUBLISHED:
        c.execute("insert into rain(day,r1,r3,r7,r15,by,at) values(?,?,?,?,?,?,?)",
                  ((today - timedelta(days=ago)).date().isoformat(), r1, r3, r7, r15, DEMO_BY, _iso(today - timedelta(hours=ago * 24))))
    c.commit(); c.close()


def refresh(rain):
    """Make the demo rainfall readings fresh again (called at start-up for a database that holds demo data)."""
    _ensure_users()
    c = store.db()
    last = c.execute("select by, at from rain order by id desc limit 1").fetchone(); c.close()
    if last is None or (last["by"] == DEMO_BY and datetime.now(timezone.utc) - datetime.fromisoformat(last["at"]) > timedelta(hours=12)):
        _add_published()
    o = store.latest_obs()
    if o is None or (o["source"] == DEMO_SOURCE and datetime.now(timezone.utc) - datetime.fromisoformat(o["fetched"]) > timedelta(hours=6)):
        _add_obs(rain)


def seed(rain, force=False):
    """Add the whole demo set. Returns False if it was already there (unless force)."""
    c = store.db()
    if _is_seeded(c) and not force:
        c.close(); return False
    now = datetime.now(timezone.utc)
    alerts = [  # (hours ago, level, title, message, place, radius, status)
        (3, "High", "Slope movement risk near Meppadi", "Heavy rain for three days. Cracks were reported on a road cutting near Meppadi. Avoid steep slopes and stream banks and keep children away from cut slopes.", "Meppadi", 5, "active"),
        (6, "Critical", "Evacuation advisory: Chooralmala and Mundakkai", "Residents of low-lying houses near the river should move to the relief camp at the Chooralmala school now. Follow instructions from the local team. In an emergency call 112.", "Chooralmala", 10, "active"),
        (10, "Moderate", "Lakkidi ghat section: avoid night travel", "Small slips on the Lakkidi ghat road. Travel only in daylight and expect delays.", "Lakkidi", 5, "active"),
        (22, "Info", "Monsoon preparedness reminder", "Know your nearest relief camp, keep a torch, phone charger and important papers ready, and check Landslide Sentinel for your area.", "", 5, "active"),
        (52, "High", "Road closed near Sulthan Bathery (cleared)", "The slip on the Bathery road has been cleared and the road is open again.", "Sulthan Bathery", 5, "closed"),
    ]
    ids = []
    for ago, level, title, msg, place, radius, status in alerts:
        la = lo = None
        if place: place, la, lo = BY_NAME[place.lower()]
        cur = c.execute("insert into alerts(at,by,level,title,message,place,lat,lon,status,radius_km) values(?,?,?,?,?,?,?,?,?,?)",
                        (_iso(now - timedelta(hours=ago)), "authority", level, TAG + title, msg, place, la, lo, status, radius))
        ids.append(cur.lastrowid)
    for i in (ids[3], ids[4]):
        c.execute("insert or ignore into acks values(?,?,?)", (i, "resident", _iso(now)))
    for k, n in enumerate((14, 9, 5, 21, 17)):   # confirmations from other (imaginary) residents, so the counts are not all zero
        for j in range(n): c.execute("insert or ignore into acks values(?,?,?)", (ids[k], f"demo_resident_{j}", _iso(now)))
    for place, r in (("Meppadi", 5), ("Chooralmala", 5)):
        n, la, lo = BY_NAME[place.lower()]
        c.execute("insert or replace into subs values(?,?,?,?,?)", ("resident", n, la, lo, r))
    log = [(30, "admin", "login", ""), (28, "authority", "login", ""), (27, "authority", "publish_rain", "2026-12-06: 1d 10 mm, 3d 38 mm"),
           (26, "resident", "register", ""), (9, "admin", "approve_authority", "authority"), (7, "authority", "login", ""),
           (6, "authority", "alert", "Critical for Chooralmala: Evacuation advisory"), (3, "authority", "alert", "High for Meppadi: Slope movement risk"),
           (2, "kalpetta_office", "request_authority", PENDING_USER[3]), (1, "admin", "login", "")]
    for ago, who_, action, detail in log:
        c.execute("insert into audit(at,who,action,detail) values(?,?,?,?)", (_iso(now - timedelta(hours=ago)), who_, action, "[demo] " + detail))
    c.execute("insert into audit(at,who,action,detail) values(?,?,?,?)", (_iso(now), "system", "demo_seed", "demonstration data added"))
    c.commit(); c.close()
    _ensure_users(); _add_published(); _add_obs(rain)
    return True


def clear():
    """Remove everything the demo added (alerts, their confirmations, demo rainfall, the demo resident's places)."""
    c = store.db()
    ids = [r[0] for r in c.execute("select id from alerts where title like ?", (TAG + "%",))]
    for i in ids: c.execute("delete from acks where alert_id=?", (i,))
    c.execute("delete from alerts where title like ?", (TAG + "%",))
    c.execute("delete from rain where by=?", (DEMO_BY,)); c.execute("delete from rain_obs where source=?", (DEMO_SOURCE,))
    c.execute("delete from subs where username='resident' and place in ('Meppadi','Chooralmala')")
    c.execute("delete from audit where action='demo_seed' or detail like '[demo]%'")
    c.execute("delete from sessions where username=?", (PENDING_USER[0],)); c.execute("delete from users where username=? and note=?", (PENDING_USER[0], PENDING_USER[3]))
    c.commit(); c.close()
    return len(ids)


def setup(rain):
    """Called once at start-up. Fresh database: add the demo set. Database that already holds demo data: refresh the readings."""
    if not enabled(): return "off"
    c = store.db()
    fresh = c.execute("select count(*) from alerts").fetchone()[0] == 0 and c.execute("select count(*) from rain").fetchone()[0] == 0
    seeded = _is_seeded(c); c.close()
    if fresh and not seeded: seed(rain); return "added"
    if seeded: refresh(rain); return "refreshed"
    return "skipped"


def active():
    c = store.db(); r = _is_seeded(c); c.close(); return r and enabled()
