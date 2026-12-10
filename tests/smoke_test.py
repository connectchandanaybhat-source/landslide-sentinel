"""Quick self-check:  python tests/smoke_test.py   (uses a temporary database, takes about 15 seconds)."""
import os, sys, tempfile
os.environ["SENTINEL_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["SENTINEL_DEMO"] = "0"   # the checks below start from an empty database; the demo data is tested at the end
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import runpy
app = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app.py"), run_name="smoke")["app"]
c = app.test_client(); ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS  " if cond else "FAIL  ") + name)
r = c.get("/api/point?lat=11.508&lon=76.137&rain=Warning").json
check("point inside study area gives a risk level", r["inside"] and r["risk"] in ("Low", "Moderate", "High", "Critical"))
check("point outside study area gives no estimate", c.get("/api/point?lat=12.6&lon=76.1").json["inside"] is False)
check("bad coordinates are rejected", c.get("/api/point?lat=abc&lon=76").status_code == 400)
e = c.post("/api/rain/evaluate", json={"r1": 5, "r3": 10}).json
check("light rain is rated Normal", e["state"] == "Normal")
e = c.post("/api/rain/evaluate", json={"r1": 90, "r3": 250}).json
check("extreme rain is rated Warning", e["state"] == "Warning")
check("replay of 10 Aug 2019 is Warning", c.get("/api/rain/replay?date=2019-08-10").json["state"] == "Warning")
check("residents cannot publish rainfall", c.post("/api/rain/publish", json={}).status_code == 401)
t = c.post("/api/login", json={"username": "authority", "password": "auth123"}).json["token"]
h = {"Authorization": "Bearer " + t}
check("authority can publish rainfall", c.post("/api/rain/publish", json={"r1": 40, "r3": 90, "r7": 150, "r15": 300}, headers=h).status_code == 200)
check("totals that shrink are rejected", c.post("/api/rain/publish", json={"r1": 90, "r3": 40, "r7": 150, "r15": 300}, headers=h).status_code == 400)
check("authority can send an alert", c.post("/api/alerts", json={"level": "High", "title": "Test", "message": "Test alert"}, headers=h).status_code == 200)
check("overlay image is served", c.get("/api/overlay/Watch.png").data[:4] == b"\x89PNG")
# ---- hardening checks (v6)
from backend import store as _st
adm = {"Authorization": "Bearer " + c.post("/api/login", json={"username": "admin", "password": "admin123"}).json["token"]}
check("invalid publish date is rejected", c.post("/api/rain/publish", json={"r1": 1, "r3": 2, "r7": 3, "r15": 4, "day": "not-a-date"}, headers=h).status_code == 400)
check("confirming a missing alert gives 404", c.post("/api/alerts/99999/ack", headers=h).status_code == 404)
c.post("/api/register", json={"username": "bob_test", "password": "bobpass1"})
c.post("/api/admin/role", json={"username": "bob_test", "role": "authority"}, headers=adm)
bh = {"Authorization": "Bearer " + c.post("/api/login", json={"username": "bob_test", "password": "bobpass1"}).json["token"]}
ok1 = c.post("/api/rain/publish", json={"r1": 1, "r3": 2, "r7": 3, "r15": 4}, headers=bh).status_code == 200
c.post("/api/admin/role", json={"username": "bob_test", "role": "resident"}, headers=adm)
check("a demoted user loses their rights at once (same session)", ok1 and c.post("/api/rain/publish", json={"r1": 1, "r3": 2, "r7": 3, "r15": 4}, headers=bh).status_code == 403)
check("sessions are kept in the database", _st.who(bh["Authorization"][7:]) is not None)
c.post("/api/logout", headers=bh)
check("a logged-out session stops working", _st.who(bh["Authorization"][7:]) is None)
codes = [c.post("/api/login", json={"username": "resident", "password": "wrong%d" % i}).status_code for i in range(6)]
check("repeated wrong passwords are blocked (HTTP 429)", codes[:5] == [401] * 5 and codes[5] == 429)
check("demo-password check lists the default accounts", set(_st.default_password_users()) >= {"admin", "authority"})
check("location check explains 'typical' with the same spot it compares against", c.get("/api/point?lat=11.508&lon=76.137&rain=Watch").json["factors"][0]["typical"] is not None)

import runpy as _r
mod = _r.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app.py"), run_name="smoke2")
def fake():
    days = [f"2026-11-{d:02d}" for d in range(1, 19)]
    vals = [5.0] * 14 + [40.0] + [10.0, 12.0, 8.0]          # 15 past days (last = 40 mm), then 3 outlook days
    return [{"daily": {"time": days, "precipitation_sum": vals}}, {"daily": {"time": days, "precipitation_sum": vals}}]
app2 = mod["app"]; mod["LIVE"]["fetch"] = fake; c2 = app2.test_client()
t2 = c2.post("/api/login", json={"username": "authority", "password": "auth123"}).json["token"]
lv = c2.get("/api/rain/live", headers={"Authorization": "Bearer " + t2}).json
check("live rainfall is parsed (1-day total 40 mm)", lv.get("totals", {}).get("r1") == 40.0 and lv["totals"]["r15"] == 110.0)
check("live outlook is summed (30 mm over 3 days)", lv.get("outlook_3day") == 30.0)
mod["LIVE"]["fetch"] = lambda: (_ for _ in ()).throw(OSError("offline"))
check("live rainfall fails safely when offline", c2.get("/api/rain/live", headers={"Authorization": "Bearer " + t2}).status_code == 502)
check("residents cannot fetch live rainfall", c2.get("/api/rain/live").status_code == 401)

# ---- v7: area-based alerts, rainfall monitor, location report, assistant
H = lambda t: {"Authorization": "Bearer " + t}
c.post("/api/register", json={"username": "meppadi_res", "password": "secret123"})
rt = c.post("/api/login", json={"username": "meppadi_res", "password": "secret123"}).json["token"]
check("a resident can follow Meppadi (5 km)", c.post("/api/me/areas", json={"place": "Meppadi", "radius_km": 5}, headers=H(rt)).status_code == 200)
a1 = c.post("/api/alerts", json={"level": "High", "title": "Meppadi slope", "message": "m", "place": "Meppadi", "radius_km": 2}, headers=h).json
a2 = c.post("/api/alerts", json={"level": "High", "title": "Bathery road", "message": "m", "place": "Sulthan Bathery", "radius_km": 5}, headers=h).json
a3 = c.post("/api/alerts", json={"level": "Info", "title": "District notice", "message": "m"}, headers=h).json
titles = [a["title"] for a in c.get("/api/alerts", headers=H(rt)).json["alerts"]]
check("Meppadi resident sees the Meppadi alert", "Meppadi slope" in titles)
check("Meppadi resident does NOT see a Sulthan Bathery alert", "Bathery road" not in titles)
check("district-wide alerts reach everyone", "District notice" in titles)
check("'show all' reveals other areas, marked not relevant", any(a["title"] == "Bathery road" and not a["relevant"] for a in c.get("/api/alerts?all=1", headers=H(rt)).json["alerts"]))
check("a visitor without an account can choose an area", "Bathery road" not in [a["title"] for a in c.get("/api/alerts?area=Meppadi").json["alerts"]])
c.post("/api/me/prefs", json={"min_level": "High"}, headers=H(rt))
check("minimum level hides lower alerts", "District notice" not in [a["title"] for a in c.get("/api/alerts", headers=H(rt)).json["alerts"]])
check("authority sees every alert and how many followers it reaches", a1["reach"] == 1 and len(c.get("/api/alerts", headers=h).json["alerts"]) >= 3)
check("an alert for an unknown place is rejected", c.post("/api/alerts", json={"level": "High", "title": "x", "message": "y", "place": "Nowhere"}, headers=h).status_code == 400)
check("a resident cannot send alerts", c.post("/api/alerts", json={"level": "High", "title": "x", "message": "y"}, headers=H(rt)).status_code == 403)

def fake6():
    days = [f"2026-11-{d:02d}" for d in range(1, 19)]
    mk = lambda base: {"daily": {"time": days, "precipitation_sum": [base] * 15 + [10.0, 12.0, 8.0]}}
    return [mk(5.0), mk(5.0), mk(5.0), mk(40.0), mk(5.0), mk(5.0)]   # the 4th point (Meppadi) is very wet
mod["LIVE"]["fetch"] = fake6
check("authority can refresh the automatic rainfall reading", c2.post("/api/rain/refresh", headers=H(t2)).status_code == 200)
_cc = _st.db(); _cc.execute("delete from rain"); _cc.commit(); _cc.close()   # nothing published: the automatic reading takes over
st = c2.get("/api/rain/status").json
check("automatic reading keeps six weather points and 15 days", len(st["automatic"]["stations"]) == 6 and len(st["automatic"]["daily"]) == 15)
check("status falls back to the automatic reading when nothing is published", st["current"]["source"] == "automatic")
pm = c2.get("/api/point?lat=11.55&lon=76.1333").json
check("a spot uses the nearest weather point (Meppadi is wetter than average)", pm["rain"]["station"] == "Meppadi" and pm["rain"]["state"] == "Warning")
check("location report has a name, nearby landslide list and an action", pm["location"]["name"] == "Near Meppadi" and len(pm["history"]["closest"]) == 5 and pm["advice"])
mod["LIVE"]["fetch"] = lambda: (_ for _ in ()).throw(OSError("offline"))
check("a failed refresh keeps the last good reading", c2.post("/api/rain/refresh", headers=H(t2)).status_code == 502 and c2.get("/api/rain/status").json["automatic"] is not None)
check("assistant answers about a place from app data", "Meppadi" in c.post("/api/assistant", json={"message": "Is it safe in Meppadi?"}).json["reply"])
check("assistant puts 112 first in an emergency", "112" in c.post("/api/assistant", json={"message": "help I am trapped"}).json["reply"])
check("assistant rejects an empty question", c.post("/api/assistant", json={"message": " "}).status_code == 400)

# ---- v10: old or averaged readings must not hide heavy rain
from datetime import datetime, timedelta, timezone
_old = (datetime.now(timezone.utc) - timedelta(hours=40)).isoformat(timespec="seconds")
_cc = _st.db(); _cc.execute("delete from rain")
_cc.execute("insert into rain(day,r1,r3,r7,r15,by,at) values(?,?,?,?,?,?,?)", (datetime.now(timezone.utc).date().isoformat(), 1, 2, 3, 4, "authority", _old)); _cc.commit(); _cc.close()
st = c2.get("/api/rain/status").json
mod["LIVE"]["fetch"] = fake6; c2.post("/api/rain/refresh", headers=H(t2)); st = c2.get("/api/rain/status").json
check("an old published Normal does not hide a fresh automatic Warning", st["current"]["state"] == "Warning" and st["current"]["source"] == "automatic")
_cc = _st.db(); _cc.execute("delete from rain")
_cc.execute("insert into rain(day,r1,r3,r7,r15,by,at) values(?,?,?,?,?,?,?)", (datetime.now(timezone.utc).date().isoformat(), 1, 2, 3, 4, "authority", _st.now())); _cc.commit(); _cc.close()
cur = c2.get("/api/rain/status").json["current"]
check("a fresh published Normal does not hide a fresh automatic Warning either", cur["state"] == "Warning" and any(o["source"] == "official" and o["state"] == "Normal" for o in cur["other_readings"]))
check("district-wide status uses the wettest weather point, not the average", cur.get("station") is not None)
_cc = _st.db(); _cc.execute("delete from rain")
_cc.execute("insert into rain(day,r1,r3,r7,r15,by,at) values(?,?,?,?,?,?,?)", ("2024-07-30", 100, 300, 500, 800, "authority", _st.now())); _cc.commit(); _cc.close()
_cc = _st.db(); _cc.execute("update rain_obs set fetched=?", (_old,)); _cc.commit(); _cc.close()
cur = c2.get("/api/rain/status").json["current"]
check("totals published for a date long past are marked old", cur["source"] == "official" and cur["stale"])
check("when everything is old, the higher reading is still shown (marked old)", cur["state"] == "Warning" and cur["stale"])

# ---- v11: 2026 demonstration rainfall, demonstration data, PDF reports
check("replay works for a 2026 demo date and is flagged as demo", (lambda r: r["demo"] is True and r["state"] == "Warning")(c.get("/api/rain/replay?date=2026-07-31").json))
check("replay of a real date is not flagged as demo", c.get("/api/rain/replay?date=2019-08-10").json["demo"] is False)
check("2026 does not change the Watch/Warning cut-offs", abs(mod["RAIN"].cut[3][90] - 98.852) < 0.01 and abs(mod["RAIN"].cut[3][97] - 173.778) < 0.01)
yr = c.get("/api/rain/year/2026").json
check("year view gives 12 months, a total and the demo flag", len(yr["months"]) == 12 and yr["total_mm"] > 1000 and yr["demo"] is True)
check("year view of a real year is not demo, and 2020 (missing) gives 404", c.get("/api/rain/year/2019").json["demo"] is False and c.get("/api/rain/year/2020").status_code == 404)
check("notable days list contains a 2026 demo day", any(i["demo"] for i in c.get("/api/rain/notable").json["items"]))
rp = c.get("/api/report/point.pdf?lat=11.508&lon=76.137&rain=Warning")
check("spot report downloads as a PDF", rp.status_code == 200 and rp.data[:5] == b"%PDF-" and "attachment" in rp.headers["Content-Disposition"])
check("spot report outside the study area is refused", c.get("/api/report/point.pdf?lat=12.6&lon=76.1").status_code == 400)
rr = c.get("/api/report/rainfall.pdf?year=2026")
check("rainfall report downloads as a PDF", rr.status_code == 200 and rr.data[:5] == b"%PDF-")
check("rainfall report rejects a non-numeric year", c.get("/api/report/rainfall.pdf?year=abc").status_code == 400)
# ---- v12: three roles on one login page, authority accounts need administrator approval
rg = c.post("/api/register", json={"username": "new_office", "password": "office1234", "role": "authority", "office": "Meppadi Panchayat"}).json
check("an authority request is created as pending", rg.get("status") == "pending")
check("an authority request needs an office name", c.post("/api/register", json={"username": "no_office1", "password": "office1234", "role": "authority"}).status_code == 400)
check("an admin account cannot be requested on the login page", c.post("/api/register", json={"username": "evil_admin", "password": "office1234", "role": "admin"}).status_code == 400)
check("a resident account is active at once (free to use)", c.post("/api/register", json={"username": "free_user1", "password": "freepass1"}).json.get("status") == "active")
lg = c.post("/api/login", json={"username": "new_office", "password": "office1234", "as": "authority"}).json
ph = {"Authorization": "Bearer " + lg["token"]}
check("a pending authority can log in on the Authority tab but is treated as a resident", lg["status"] == "pending" and lg["role"] == "resident" and lg["account_role"] == "authority")
check("a pending authority cannot publish rainfall", c.post("/api/rain/publish", json={"r1": 1, "r3": 2, "r7": 3, "r15": 4}, headers=ph).status_code == 403)
check("a pending authority cannot send alerts", c.post("/api/alerts", json={"level": "High", "title": "x", "message": "y"}, headers=ph).status_code == 403)
check("a pending authority cannot close alerts", c.post("/api/alerts/1/close", headers=ph).status_code == 403)
check("the refusal explains that approval is needed", "approve" in c.post("/api/rain/publish", json={}, headers=ph).json["error"])
check("a resident cannot approve accounts", c.post("/api/admin/approve", json={"username": "new_office", "decision": "approve"}, headers=H(rt)).status_code == 403)
check("a pending authority cannot approve itself", c.post("/api/admin/approve", json={"username": "new_office", "decision": "approve"}, headers=ph).status_code == 403)
check("admin sees the request with the office name", any(u["username"] == "new_office" and u["status"] == "pending" and "Meppadi" in u["note"] for u in c.get("/api/admin/users", headers=adm).json["users"]))
check("admin can approve", c.post("/api/admin/approve", json={"username": "new_office", "decision": "approve"}, headers=adm).status_code == 200)
check("after approval the same session can publish rainfall", c.post("/api/rain/publish", json={"r1": 1, "r3": 2, "r7": 3, "r15": 4}, headers=ph).status_code == 200)
check("after approval the same session can send alerts", c.post("/api/alerts", json={"level": "Info", "title": "ok", "message": "ok"}, headers=ph).status_code == 200)
c.post("/api/admin/approve", json={"username": "new_office", "decision": "reject"}, headers=adm)
check("a rejected account loses its session at once", c.get("/api/me", headers=ph).json["user"] is None and c.post("/api/rain/publish", json={"r1": 1, "r3": 2, "r7": 3, "r15": 4}, headers=ph).status_code == 401)
check("a rejected account cannot log in", c.post("/api/login", json={"username": "new_office", "password": "office1234"}).status_code == 403)
check("logging in on the wrong tab is refused", c.post("/api/login", json={"username": "authority", "password": "auth123", "as": "resident"}).status_code == 403 and c.post("/api/login", json={"username": "free_user1", "password": "freepass1", "as": "admin"}).status_code == 403)
check("the right tab works for all three roles", all(c.post("/api/login", json={"username": u, "password": p, "as": r}).status_code == 200 for u, p, r in (("free_user1", "freepass1", "resident"), ("authority", "auth123", "authority"), ("admin", "admin123", "admin"))))
check("only administrators can use the approval route", c.post("/api/admin/approve", json={"username": "authority", "decision": "reject"}, headers=h).status_code == 403)

from backend import demo as _demo
_demo_db = _st.db()
for tbl in ("alerts", "acks", "rain", "rain_obs", "subs"): _demo_db.execute(f"delete from {tbl}")
_demo_db.execute("delete from audit where action='demo_seed'"); _demo_db.commit(); _demo_db.close()
check("demo data is added to an empty database", _demo.seed(mod["RAIN"]) is True and len(c.get("/api/alerts?all=1", headers=h).json["alerts"]) == 5)
check("demo data is not added twice", _demo.seed(mod["RAIN"]) is False)
st = c.get("/api/rain/status").json
check("demo gives a fresh rainfall status with 15 days, 6 points and a history", st["current"]["state"] in ("Watch", "Warning") and len(st["automatic"]["daily"]) == 15 and len(st["automatic"]["stations"]) == 6 and len(st["history"]) == 3 and st["automatic"]["demo"] is True)
check("demo resident follows two places and sees the demo alerts for them", len(_st.subscriptions("resident")) == 2)
check("demo has an authority request waiting for approval, and admin activity log entries", _st.get_user("kalpetta_office")["status"] == "pending" and any("[demo]" in a["detail"] for a in c.get("/api/admin/users", headers=adm).json["audit"]))
check("demo data can be removed again", _demo.clear() == 5 and len(c.get("/api/alerts?all=1", headers=h).json["alerts"]) == 0 and c.get("/api/rain/status").json["history"] == [] and _st.get_user("kalpetta_office") is None)
print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED"); sys.exit(0 if ok else 1)
