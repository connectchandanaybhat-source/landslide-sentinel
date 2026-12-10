"""Landslide Sentinel - web server.  Run:  python app.py   then open http://127.0.0.1:8000"""
import os, sys, time, json, urllib.parse, urllib.request
from datetime import datetime, date, timezone
from functools import wraps
from flask import Flask, jsonify, request, Response, send_from_directory

ROOT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ROOT)
from backend import store
from backend.geo import Geo, RAIN_NAMES, risk_level
from backend.rain import Rain, WINDOWS
from backend import places as PL, assistant as AI, notify, demo as DEMO, report as REPORT
import threading

app = Flask(__name__, static_folder=None)
print("Starting Landslide Sentinel: training the terrain model on real Wayanad landslides (takes a few seconds)...")
store.init(); GEO = Geo(); RAIN = Rain()
DEMO_STATE = DEMO.setup(RAIN)   # 'added' on a brand-new database (demonstration alerts and rainfall), 'off' if SENTINEL_DEMO=0
EVIDENCE = json.load(open(os.path.join(ROOT, "data", "evidence.json")))
_weak = store.default_password_users()
if _weak:
    print("WARNING: these accounts still use the built-in demo password: " + ", ".join(_weak)
          + ".  Change them with:  python manage.py password <user> <NewPassword>")
RANK = {"Normal": 0, "Watch": 1, "Warning": 2}
PLACES = PL.PLACES  # approximate town-centre positions (about 2 km), listed in data/places.json; the terrain is read at the exact point
ADVICE = {
    "Low": "No special action. Keep an eye on official rainfall updates during the monsoon.",
    "Moderate": "Stay alert. Check official updates, avoid unnecessary travel on steep or cut slopes, and know your nearest safe place.",
    "High": "Avoid steep slopes, road cuttings and stream banks. Be ready to move to safer ground and follow instructions from local authorities.",
    "Critical": "Follow evacuation instructions from the authorities immediately. Move away from steep slopes and streams. In an emergency call 112.",
}


def token():
    h = request.headers.get("Authorization", ""); return h[7:] if h.startswith("Bearer ") else ""


def need(*roles):
    def deco(fn):
        @wraps(fn)
        def inner(*a, **k):
            u = store.who(token())
            if not u: return jsonify(error="Please log in first."), 401
            if roles and u["role"] not in roles:
                if u.get("account_role") == "authority" and u["status"] == "pending":
                    return jsonify(error="Your authority account is waiting for an administrator to approve it. Until then you can look but not make changes."), 403
                return jsonify(error="Your role cannot do this."), 403
            request.user = u; return fn(*a, **k)
        return inner
    return deco


def body():
    b = request.get_json(force=True, silent=True)
    if not isinstance(b, dict): raise ValueError("The request was not in the expected format.")
    return b


def num(v, lo, hi, name):
    try: x = float(v)
    except (TypeError, ValueError): raise ValueError(f"{name} must be a number.")
    if not (lo <= x <= hi): raise ValueError(f"{name} must be between {lo} and {hi}.")
    return x


def published():
    r = store.current_rain()
    if not r: return None
    mm = {1: r["r1"], 3: r["r3"], 7: r["r7"], 15: r["r15"]}
    ev = RAIN.evaluate(mm); at = datetime.fromisoformat(r["at"])
    age = (datetime.now(timezone.utc) - at).total_seconds() / 3600
    try: day_gap = (datetime.now(timezone.utc).date() - datetime.fromisoformat(r["day"]).date()).days
    except ValueError: day_gap = 99
    # old if it was typed in more than 24 h ago, OR if the totals are for a day more than 2 days back
    # (an authority can publish last week's totals just now; they must not pass as current conditions)
    return dict(day=r["day"], by=r["by"], at=r["at"], age_hours=round(age, 1), stale=age > PUB_FRESH_H or day_gap > 2, source="official", demo=r["by"] == DEMO.DEMO_BY, **ev)


PUB_FRESH_H = 24    # a published status older than this is shown as old
AUTO_FRESH_H = 12   # an automatic reading older than this is shown as old and is not used for the map


def automatic():
    """Latest automatic Open-Meteo reading. It has NOT been reviewed by an authority, and the map says so."""
    o = store.latest_obs()
    if not o: return None
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(o["fetched"])).total_seconds() / 3600
    ev = RAIN.evaluate({1: o["r1"], 3: o["r3"], 7: o["r7"], 15: o["r15"]})
    d = [x["mm"] for x in o["daily"]]; last3, prev3 = sum(d[-3:]), sum(d[-6:-3])
    trend = "rising" if last3 > prev3 * 1.25 + 5 else "easing" if last3 < prev3 * 0.75 - 5 else "steady"
    o3 = round(sum(x["mm"] or 0 for x in o["outlook"]), 1)
    is_demo = o["source"] == DEMO.DEMO_SOURCE
    return dict(day=o["as_of"], by="DEMO automatic reading (not real measurements)" if is_demo else "automatic reading (Open-Meteo, not reviewed)", at=o["fetched"], age_hours=round(age, 1), stale=age > AUTO_FRESH_H,
                source="automatic", demo=is_demo, trend=trend, daily=o["daily"], outlook=o["outlook"], outlook_3day=o3,
                outlook_state=RAIN.evaluate({3: o3})["state"], stations=o["stations"], **ev)


def _at_spot(auto, lat, lon):
    """The automatic reading for one spot: the nearest of the six weather points. With no spot (the district-wide chip and
    the map colours) the WETTEST point is used, because the average of six points can hide one point with heavy rain."""
    a = dict(auto)
    sts = a.get("stations") or []
    if not sts: return a
    def ev(st): return RAIN.evaluate({w: st["totals"][f"r{w}"] for w in WINDOWS})
    if lat is not None: st = min(sts, key=lambda q: PL.km(lat, lon, q["lat"], q["lon"]))
    else: st = max(sts, key=lambda q: (RANK[ev(q)["state"]], max((x["pct"] or 0) for x in ev(q)["windows"])))
    e = ev(st)
    if lat is not None or RANK[e["state"]] > RANK[a["state"]]:
        a.update(e); a["station"] = st["name"]
    return a


def effective(lat=None, lon=None):
    """The rain status the map and the location report use.

    Safety rule: an old or less detailed reading must never hide heavy rain.
      * Fresh readings (published < 24 h and for today or the last 2 days; automatic < 12 h) are compared and the HIGHER state wins,
        so a published "Normal" cannot cover an automatic "Warning", and a calm automatic reading cannot cover a published "Warning".
      * If nothing is fresh, the higher of the old readings is shown, marked old, not the one that happens to be newest or official.
      * An old reading that is higher than the one in use is listed under `other_readings` so the page can say so.
    For a clicked spot the automatic reading of the nearest weather point is used; district-wide, the wettest point."""
    pub, auto = published(), automatic()
    if auto: auto = _at_spot(auto, lat, lon)
    cands = [c for c in (pub, auto) if c and c["state"] in RANK]
    if not cands: return None
    pool = [c for c in cands if not c["stale"]] or cands
    pick = max(pool, key=lambda c: (RANK[c["state"]], c["source"] == "official", -c["age_hours"]))
    pick = dict(pick)
    pick["other_readings"] = [dict(source=c["source"], state=c["state"], stale=c["stale"], age_hours=c["age_hours"], day=c["day"],
                                   higher=RANK[c["state"]] > RANK[pick["state"]])
                              for c in cands if c is not pick and not (c["source"] == pick["source"])]
    pick["hidden_risk"] = any(o["higher"] for o in pick["other_readings"])
    return pick


MON = dict(enabled=False, every_minutes=0, last_try=None, last_ok=None, error=None)


def poll_rain():
    """Fetch the latest rainfall and keep it as an automatic reading. Never raises."""
    MON["last_try"] = store.now()
    try:
        out = parse_live(LIVE["fetch"]())
        store.save_obs(out["as_of"], out["totals"], out["daily"], out["stations"], out["outlook"], out["source"])
        MON.update(last_ok=store.now(), error=None); return out
    except Exception as e:
        MON["error"] = "Could not get the latest rainfall (" + (str(e)[:80] or type(e).__name__) + "). The last good reading stays in use until it gets old."; return None


def _poll_loop():
    while True:
        poll_rain(); time.sleep(MON["every_minutes"] * 60)


@app.after_request
def headers(r):
    r.headers.setdefault("X-Content-Type-Options", "nosniff")
    r.headers.setdefault("X-Frame-Options", "DENY")
    r.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return r


@app.errorhandler(ValueError)
def bad(e): return jsonify(error=str(e)), 400


# ---------------- pages and static
@app.get("/")
def home(): return send_from_directory(os.path.join(ROOT, "frontend"), "index.html")


@app.get("/static/<path:name>")
def static_files(name): return send_from_directory(os.path.join(ROOT, "frontend"), name, max_age=0)


@app.get("/api/meta")
def meta():
    return jsonify(bounds=GEO.bounds(), places=[dict(name=n, lat=a, lon=b, inside=GEO.cell(a, b) is not None) for n, a, b in PLACES],
                   area_share={"Low": GEO.share[1], "Medium": GEO.share[2], "High": GEO.share[3]},
                   rain_range=[RAIN.first.isoformat(), RAIN.last.isoformat()], windows=list(WINDOWS), demo=DEMO.active())


@app.get("/api/overlay/<mode>.png")
def overlay(mode):
    if mode not in ("sus", *RAIN_NAMES): return jsonify(error="unknown mode"), 404
    return Response(GEO.overlay(mode), mimetype="image/png", headers={"Cache-Control": "no-cache"})


# ---------------- location check
def point_data(lat, lon, src="published"):
    """Everything known about one spot (used by the map report and by the PDF report)."""
    loc = PL.describe(lat, lon); p = GEO.point(lat, lon)
    if p is None:
        return dict(inside=False, lat=lat, lon=lon, location=loc, message="This spot is outside the study area (the land around the mapped Wayanad landslides), so no estimate is given.")
    rain = None
    if src == "published":
        e = effective(lat, lon)
        if e: rain = {k: e.get(k) for k in ("state", "source", "stale", "day", "by", "age_hours", "station", "trend", "windows", "why", "other_readings", "hidden_risk", "demo")}
    elif src in RAIN_NAMES: rain = dict(state=src, source="scenario", stale=False, day=None)
    risk = None
    if rain and rain["state"] in RAIN_NAMES:
        risk = risk_level(p["sus_class"], RAIN_NAMES.index(rain["state"]))
    here = [dict(id=a["id"], level=a["level"], title=a["title"], place=a["place"]) for a in store.list_alerts(None)
            if a["status"] == "active" and notify.relevant(a, [dict(place="here", lat=lat, lon=lon, radius_km=1)])[0]]
    return dict(inside=True, lat=lat, lon=lon, location=loc, rain=rain, risk=risk, advice=ADVICE.get(risk) if risk else None, alerts_here=here, **p)


@app.get("/api/point")
def point():
    lat, lon = num(request.args.get("lat"), -90, 90, "Latitude"), num(request.args.get("lon"), -180, 180, "Longitude")
    return jsonify(point_data(lat, lon, request.args.get("rain", "published")))


def pdf_response(data, name):
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in name).strip("-")[:60] or "report"
    return Response(data, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="{safe}-{datetime.now().strftime("%Y-%m-%d")}.pdf"', "Cache-Control": "no-store"})


@app.get("/api/report/point.pdf")
def report_point():
    """Downloadable PDF for one spot: the same facts as the map report (current rain status or the chosen scenario)."""
    lat, lon = num(request.args.get("lat"), -90, 90, "Latitude"), num(request.args.get("lon"), -180, 180, "Longitude")
    r = point_data(lat, lon, request.args.get("rain", "published"))
    if not r["inside"]: raise ValueError("This spot is outside the study area, so there is no report for it.")
    matrix = [[risk_level(g, j) for j in range(3)] for g in (1, 2, 3)]
    rn = r.get("rain") or {}
    pdf = REPORT.point_pdf(r, None, demo=bool(rn.get("demo")) or DEMO.active(), matrix=matrix, names=list(RAIN_NAMES))
    return pdf_response(pdf, "landslide-sentinel-" + (r["location"].get("town") or r["location"]["name"]))


# ---------------- rainfall
@app.get("/api/rain/current")
def rain_current(): return jsonify(current=effective())


@app.get("/api/rain/status")
def rain_status():
    """Everything the rainfall page shows: the status in use, the reviewed (official) reading, the latest automatic reading, history."""
    auto = automatic(); eff = effective()
    return jsonify(current=eff and {k: v for k, v in eff.items() if k not in ("stations", "daily")}, official=published(), automatic=auto,
                   history=store.rain_history(10), monitor=MON)


@app.post("/api/rain/refresh")
@need("authority", "admin")
def rain_refresh():
    out = poll_rain()
    if not out: return jsonify(error=MON["error"]), 502
    store.log(request.user["username"], "refresh_rain", out["as_of"]); return jsonify(ok=True, as_of=out["as_of"])


@app.post("/api/rain/evaluate")
def rain_eval():
    b = body(); mm = {}
    for k in WINDOWS:
        v = b.get(f"r{k}")
        mm[k] = None if v in (None, "") else num(v, 0, 1500, f"{k}-day rainfall")
    return jsonify(RAIN.evaluate(mm))


@app.get("/api/rain/replay")
def rain_replay():
    d = request.args.get("date", "")
    try: w = RAIN.ending(d)
    except Exception: w = None
    if not w: return jsonify(error=f"No complete rainfall record for that date (data covers {RAIN.first.year}-{RAIN.last.year}, without 2020)."), 404
    return jsonify(date=d, demo=RAIN.is_demo(d), totals={f"r{k}": None if v is None else round(v, 1) for k, v in w.items()}, **RAIN.evaluate(w))


@app.get("/api/rain/notable")
def rain_notable():
    return jsonify(items=RAIN.notable(), first=RAIN.first.isoformat(), last=RAIN.last.isoformat(), real_last=RAIN.real_last.isoformat(),
                   years=sorted({int(y) for y in RAIN.series.dropna().index.year}), demo_from=RAIN.demo_from.date().isoformat() if RAIN.demo_from is not None else None)


@app.get("/api/rain/year/<int:year>")
def rain_year(year):
    """Monthly totals, wettest days and Watch/Warning day counts for one year (2026 is demonstration data)."""
    y = RAIN.year_summary(year)
    if not y: return jsonify(error=f"No rainfall data for {year}."), 404
    return jsonify(y)


@app.get("/api/report/rainfall.pdf")
def report_rainfall():
    """Downloadable PDF of the rainfall page: status in use, 15-day chart, weather points, publications and one year's summary."""
    try: year = int(request.args.get("year", RAIN.last.year))
    except ValueError: raise ValueError("The year must be a number.")
    y = RAIN.year_summary(year) or RAIN.year_summary(RAIN.last.year)
    cur, auto = effective(), automatic()
    pdf = REPORT.rain_pdf(cur, published(), auto, store.rain_history(10), y, demo=bool((cur or {}).get("demo")) or bool(y and y["demo"]) or DEMO.active())
    return pdf_response(pdf, "landslide-sentinel-rainfall")


@app.post("/api/rain/publish")
@need("authority", "admin")
def rain_publish():
    b = body(); v = {k: num(b.get(f"r{k}"), 0, 1500, f"{k}-day rainfall") for k in WINDOWS}
    if not (v[1] <= v[3] <= v[7] <= v[15]): raise ValueError("Totals must grow with the period: 1-day ≤ 3-day ≤ 7-day ≤ 15-day.")
    day = str(b.get("day") or datetime.now().date().isoformat())[:10]
    try: date.fromisoformat(day)
    except ValueError: raise ValueError("The date must look like 2026-07-30.")
    store.publish_rain(day, v[1], v[3], v[7], v[15], request.user["username"])
    store.log(request.user["username"], "publish_rain", f"{day}: {v}")
    return jsonify(current=published())


# ---------------- optional live rainfall (Open-Meteo, free for non-commercial use, no key)
STATION_NAMES = ["Kalpetta", "Mananthavady", "Sulthan Bathery", "Meppadi", "Vythiri", "Panamaram"]
LIVE_POINTS = [(11.6085, 76.0830), (11.8014, 76.0044), (11.6652, 76.2569), (11.5500, 76.1333), (11.5583, 76.0333), (11.7300, 76.0770)]


def fetch_live():
    """Past 15 complete days plus a 3-day outlook, averaged over six points in Wayanad."""
    q = urllib.parse.urlencode({"latitude": ",".join(str(a) for a, _ in LIVE_POINTS), "longitude": ",".join(str(b) for _, b in LIVE_POINTS),
                                "daily": "precipitation_sum", "past_days": 15, "forecast_days": 3, "timezone": "Asia/Kolkata"})
    req = urllib.request.Request("https://api.open-meteo.com/v1/forecast?" + q, headers={"User-Agent": "LandslideSentinel/1.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.load(r)


LIVE = {"fetch": fetch_live}  # kept in a dict so tests can replace it


def parse_live(data):
    pts = data if isinstance(data, list) else [data]
    times = pts[0]["daily"]["time"]; n = len(times)
    if n < 18: raise ValueError("The weather service returned too few days.")
    avg = []
    for i in range(n):
        v = [p["daily"]["precipitation_sum"][i] for p in pts if p["daily"]["precipitation_sum"][i] is not None]
        avg.append(None if not v else sum(v) / len(v))
    past = avg[:15]
    if any(v is None for v in past[-15:]): raise ValueError("The weather service returned incomplete rainfall for the last 15 days.")
    totals = {f"r{k}": round(sum(past[-k:]), 1) for k in (1, 3, 7, 15)}
    outlook = [dict(date=times[i], mm=None if avg[i] is None else round(avg[i], 1)) for i in range(15, 18)]
    o3 = round(sum(o["mm"] or 0 for o in outlook), 1)
    daily = [dict(date=times[i], mm=round(past[i], 1)) for i in range(15)]
    stations = []  # the same totals worked out for each of the six points, so a town can use the reading nearest to it
    for k, p in enumerate(pts):
        sv = p["daily"]["precipitation_sum"][:15]
        if len(pts) != len(STATION_NAMES) or any(v is None for v in sv): continue
        t = {f"r{w}": round(sum(sv[-w:]), 1) for w in WINDOWS}
        stations.append(dict(name=STATION_NAMES[k], lat=LIVE_POINTS[k][0], lon=LIVE_POINTS[k][1], totals=t,
                             state=RAIN.evaluate({w: t[f"r{w}"] for w in WINDOWS})["state"]))
    return dict(as_of=times[14], totals=totals, daily=daily, stations=stations, outlook=outlook, outlook_3day=o3,
                outlook_state=RAIN.evaluate({3: o3})["state"], source="Open-Meteo (free, non-commercial use)",
                note="The Watch and Warning bands come from IMD rainfall history. Open-Meteo is a different source, so totals can differ a little. Review the numbers before publishing.")


@app.get("/api/rain/live")
@need("authority", "admin")
def rain_live():
    try:
        out = parse_live(LIVE["fetch"]())
    except (ValueError, KeyError, IndexError) as e:
        return jsonify(error=f"Could not read the weather data: {e}"), 502
    except Exception:
        return jsonify(error="Could not reach the weather service. Check the internet connection or enter the totals by hand."), 502
    store.log(request.user["username"], "fetch_live_rain", out["as_of"])
    return jsonify(out)


# ---------------- accounts
@app.post("/api/login")
def login():
    b = body(); name = str(b.get("username", "")).strip()
    key = f"login:{request.remote_addr}:{name.lower()}"
    if store.throttled(key, 5, 300):
        return jsonify(error="Too many wrong attempts. Wait 5 minutes and try again."), 429
    r = store.login(name, str(b.get("password", "")))
    if r == "rejected":
        return jsonify(error="An administrator did not approve this account. Ask the administrator, or use a resident account."), 403
    if not r:
        store.note_attempt(key); return jsonify(error="Wrong username or password."), 401
    want = b.get("as")   # the tab chosen on the login page; the account must belong to it
    if want in store.ROLES and want != r[3]:
        store.logout(r[0]); a = {"resident": "a resident", "authority": "an authority", "admin": "an administrator"}[r[3]]
        return jsonify(error=f"This is {a} account. Choose the {r[3].capitalize()} tab to log in."), 403
    store.clear_attempts(key); store.log(r[1], "login"); return jsonify(token=r[0], username=r[1], role=r[2], account_role=r[3], status=r[4])


@app.post("/api/register")
def register():
    key = f"register:{request.remote_addr}"
    if store.throttled(key, 10, 3600): return jsonify(error="Too many new accounts from this address. Try again later."), 429
    b = body(); u = str(b.get("username", "")).strip(); p = str(b.get("password", ""))
    role = b.get("role", "resident")
    if role not in ("resident", "authority"): raise ValueError("Only resident and authority accounts can be requested here.")
    office = str(b.get("office", "")).strip()
    if role == "authority" and not (3 <= len(office) <= 80): raise ValueError("Enter your office or department (3 to 80 characters) so the administrator can check your request.")
    if not (3 <= len(u) <= 30) or not u.replace("_", "").replace(".", "").isalnum(): raise ValueError("Username: 3-30 letters, digits, dot or underscore.")
    if not (8 <= len(p) <= 128) or not any(c.isalpha() for c in p) or not any(c.isdigit() for c in p): raise ValueError("Password needs at least 8 characters with a letter and a number.")
    if not u.isascii(): raise ValueError("Username: use English letters, digits, dot or underscore.")
    if store.username_taken(u): return jsonify(error="That username is taken."), 409
    try: store.add_user(u, p, role, status="active" if role == "resident" else "pending", note=office if role == "authority" else "")
    except Exception: return jsonify(error="That username is taken."), 409
    store.note_attempt(key); store.log(u, "register" if role == "resident" else "request_authority", office); return jsonify(ok=True, status="active" if role == "resident" else "pending")


@app.post("/api/logout")
def logout(): store.logout(token()); return jsonify(ok=True)


@app.get("/api/me")
def me():
    u = store.who(token()); return jsonify(user=u)


# ---------------- alerts, and who gets which one
def viewer_areas():
    """The places this viewer follows: a logged-in person's saved areas, otherwise the ?area= choice made in the browser."""
    u = store.who(token())
    if u and u["role"] == "resident": return u, store.subscriptions(u["username"]), store.min_level(u["username"])
    if u: return u, [], "Info"           # authorities and admins see every alert
    name = request.args.get("area", "")
    if name.lower() in PL.BY_NAME:
        n, la, lo = PL.BY_NAME[name.lower()]; r = request.args.get("radius", "5")
        return None, [dict(place=n, lat=la, lon=lo, radius_km=float(r) if r in ("2", "5", "10", "20") else 5.0)], "Info"
    return None, [], "Info"


@app.get("/api/alerts")
def alerts():
    u, subs, minlvl = viewer_areas(); staff = bool(u and u["role"] != "resident")
    rows = store.list_alerts(u["username"] if u else None); out = []; hidden = 0
    for a in rows:
        ok, why = (True, "All alerts (authority view)") if staff or not subs else notify.relevant(a, subs)
        if ok and not staff and not notify.level_ok(a, minlvl): ok, why = False, None
        a["relevant"], a["why"] = ok, why
        if staff and len(out) < 30: a["reach"] = store.subscriber_count(*(notify.centre(a) or (None, None)), a["radius_km"] or 5)
        if ok or request.args.get("all") == "1": out.append(a)
        else: hidden += 1
    return jsonify(alerts=out, hidden=hidden, needs_area=not subs and not staff, areas=subs, min_level=minlvl)


@app.post("/api/alerts")
@need("authority", "admin")
def alert_new():
    b = body(); level = b.get("level")
    if level not in notify.LEVELS: raise ValueError("Choose a level.")
    title, msg = str(b.get("title", "")).strip()[:120], str(b.get("message", "")).strip()[:600]
    if not title or not msg: raise ValueError("Add a title and a message.")
    place = str(b.get("place", "")).strip(); lat = lon = None; radius = 5
    if place:
        if place.lower() not in PL.BY_NAME: raise ValueError("Choose a place from the list, or the whole district.")
        place, lat, lon = PL.BY_NAME[place.lower()]
        radius = num(b.get("radius_km", 5), 1, 50, "Radius")
    i = store.add_alert(request.user["username"], level, title, msg, place, lat, lon, radius)
    reach = store.subscriber_count(lat, lon, radius)
    store.log(request.user["username"], "alert", f"#{i} {level} for {place or 'whole district'}: {title}"); return jsonify(id=i, reach=reach)


@app.get("/api/me/areas")
@need("resident", "authority", "admin")
def my_areas():
    return jsonify(areas=store.subscriptions(request.user["username"]), min_level=store.min_level(request.user["username"]))


@app.post("/api/me/areas")
@need("resident", "authority", "admin")
def my_areas_add():
    b = body(); name = str(b.get("place", "")).lower()
    if name not in PL.BY_NAME: raise ValueError("Choose a place from the list.")
    r = num(b.get("radius_km", 5), 1, 50, "Radius")
    if len(store.subscriptions(request.user["username"])) >= 5 and not any(x["place"].lower() == name for x in store.subscriptions(request.user["username"])):
        raise ValueError("You can follow up to 5 places.")
    n, la, lo = PL.BY_NAME[name]; store.add_sub(request.user["username"], n, la, lo, r); return jsonify(ok=True)


@app.delete("/api/me/areas/<place>")
@need("resident", "authority", "admin")
def my_areas_del(place): store.remove_sub(request.user["username"], place); return jsonify(ok=True)


@app.post("/api/me/prefs")
@need("resident", "authority", "admin")
def my_prefs():
    lvl = body().get("min_level")
    if lvl not in notify.LEVELS: raise ValueError("Choose a level.")
    store.set_min_level(request.user["username"], lvl); return jsonify(ok=True)


@app.post("/api/alerts/<int:i>/ack")
@need("resident", "authority", "admin")
def alert_ack(i):
    if not store.alert_exists(i): return jsonify(error="That alert does not exist."), 404
    store.ack(i, request.user["username"]); return jsonify(ok=True)


@app.post("/api/alerts/<int:i>/close")
@need("authority", "admin")
def alert_close(i):
    if not store.alert_exists(i): return jsonify(error="That alert does not exist."), 404
    store.close_alert(i); store.log(request.user["username"], "close_alert", f"#{i}"); return jsonify(ok=True)


# ---------------- AI assistant
@app.post("/api/assistant")
def assistant():
    u = store.who(token()); key = f"ai:{request.remote_addr}"
    if store.throttled(key, 40 if u else 15, 600): return jsonify(error="You are asking quickly. Please wait a few minutes and try again."), 429
    b = body(); msg = str(b.get("message", "")).strip()[:600]
    if not msg: raise ValueError("Type a question first.")
    store.note_attempt(key)
    hist = [dict(role=h["role"], text=str(h.get("text", ""))[:600]) for h in (b.get("history") if isinstance(b.get("history"), list) else [])[-6:] if isinstance(h, dict) and h.get("role") in ("user", "assistant")]
    focus = b.get("focus") or {}
    ctx = AI.Context(geo=GEO, rain=RAIN, effective=effective, risk_level=risk_level, advice=ADVICE, alerts=alerts_for_ai(u, b.get("area")), user=u,
                     focus=(float(focus["lat"]), float(focus["lon"])) if isinstance(focus, dict) and "lat" in focus and "lon" in focus else None)
    return jsonify(AI.answer(msg, hist, ctx))


def alerts_for_ai(u, area):
    """Active alerts this person would see on the Alerts page (so the assistant never reads out alerts for other areas)."""
    if u and u["role"] == "resident": subs = store.subscriptions(u["username"])
    elif u: subs = []
    elif area and str(area).lower() in PL.BY_NAME: n, la, lo = PL.BY_NAME[str(area).lower()]; subs = [dict(place=n, lat=la, lon=lo, radius_km=5.0)]
    else: subs = []
    return [a for a in store.list_alerts(None) if a["status"] == "active" and (not subs or notify.relevant(a, subs)[0])]


# ---------------- evidence and admin
@app.get("/api/evidence")
def evidence():
    e = dict(EVIDENCE); e["area_share"] = {"Low": GEO.share[1], "Medium": GEO.share[2], "High": GEO.share[3]}
    e["notable"] = RAIN.notable(); return jsonify(e)


@app.get("/api/admin/users")
@need("admin")
def admin_users(): return jsonify(users=store.users(), audit=store.audit())


@app.post("/api/admin/approve")
@need("admin")
def admin_approve():
    """Approve or reject an authority account. Until it is approved the account is treated as a resident."""
    b = body(); name, d = str(b.get("username", "")), b.get("decision")
    if d not in ("approve", "reject"): raise ValueError("Choose approve or reject.")
    u = store.get_user(name)
    if not u or u["role"] != "authority": raise ValueError("That is not an authority account.")
    store.set_status(u["username"], "active" if d == "approve" else "rejected")
    store.log(request.user["username"], "approve_authority" if d == "approve" else "reject_authority", u["username"]); return jsonify(ok=True)


@app.post("/api/admin/role")
@need("admin")
def admin_role():
    b = body(); u, r = str(b.get("username", "")), b.get("role")
    if r not in store.ROLES: raise ValueError("Unknown role.")
    if u == request.user["username"]: raise ValueError("You cannot change your own role.")
    if not store.get_user(u): raise ValueError("Unknown account.")
    store.set_role(u, r); store.log(request.user["username"], "set_role", f"{u} -> {r}"); return jsonify(ok=True)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    if os.environ.get("SENTINEL_AUTO_RAIN", "1") != "0":   # set SENTINEL_AUTO_RAIN=0 to switch the automatic rainfall readings off
        MON.update(enabled=True, every_minutes=int(os.environ.get("SENTINEL_RAIN_MINUTES", 180)))
        threading.Thread(target=_poll_loop, daemon=True).start()
    print(f"Ready. Open http://127.0.0.1:{port}   (default logins are listed in README.md; change them before sharing)")
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
