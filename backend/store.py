"""Users, sessions, published rainfall, alerts and the audit log (SQLite, one small file)."""
import hashlib, hmac, os, secrets, sqlite3, time
from collections import defaultdict, deque
from datetime import datetime, timezone

DB_PATH = os.environ.get("SENTINEL_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "sentinel.db"))
ROLES = ("resident", "authority", "admin")
SESSION_HOURS = 12
DEFAULT_LOGINS = {"admin": "admin123", "authority": "auth123", "resident": "user123"}
_attempts = defaultdict(deque)  # rate-limit memory: key -> timestamps


def throttled(key, limit, window):
    """True if `key` already used up `limit` attempts in the last `window` seconds."""
    q = _attempts[key]; t = time.time()
    while q and q[0] < t - window: q.popleft()
    return len(q) >= limit


def note_attempt(key):
    _attempts[key].append(time.time())


def clear_attempts(key):
    _attempts.pop(key, None)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db():
    c = sqlite3.connect(DB_PATH, check_same_thread=False); c.row_factory = sqlite3.Row
    return c


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 150000).hex()


def init():
    c = db()
    c.executescript("""
    create table if not exists users(username text primary key, salt text, pw text, role text, created text);
    create table if not exists rain(id integer primary key autoincrement, day text, r1 real, r3 real, r7 real, r15 real, by text, at text);
    create table if not exists alerts(id integer primary key autoincrement, at text, by text, level text, title text, message text,
                                       place text, lat real, lon real, status text default 'active');
    create table if not exists acks(alert_id integer, username text, at text, primary key(alert_id, username));
    create table if not exists audit(id integer primary key autoincrement, at text, who text, action text, detail text);
    create table if not exists sessions(tok text primary key, username text, expires real);
    create table if not exists subs(username text, place text, lat real, lon real, radius_km real, primary key(username, place));
    create table if not exists prefs(username text primary key, min_level text default 'Info');
    create table if not exists rain_obs(id integer primary key autoincrement, fetched text, as_of text, r1 real, r3 real, r7 real, r15 real,
                                         daily text, stations text, outlook text, source text);
    """)
    cols = [r[1] for r in c.execute("pragma table_info(alerts)")]
    if "radius_km" not in cols:  # databases made by version 6 get the new column
        c.execute("alter table alerts add column radius_km real default 5")
    ucols = [r[1] for r in c.execute("pragma table_info(users)")]
    if "status" not in ucols:  # accounts made before v12 are all approved
        c.execute("alter table users add column status text default 'active'")
    if "note" not in ucols:
        c.execute("alter table users add column note text default ''")
    if c.execute("select count(*) from users").fetchone()[0] == 0:
        for u, p, r in (("admin", "admin123", "admin"), ("authority", "auth123", "authority"), ("resident", "user123", "resident")):
            add_user(u, p, r, c)
    c.commit(); c.close()


STATUSES = ("active", "pending", "rejected")


def add_user(username, password, role="resident", conn=None, status="active", note=""):
    """status: 'active' (can use the account), 'pending' (authority waiting for an administrator) or 'rejected'."""
    c = conn or db(); salt = secrets.token_hex(16)
    c.execute("insert into users(username,salt,pw,role,created,status,note) values(?,?,?,?,?,?,?)", (username, salt, _hash(password, salt), role, now(), status, note[:120]))
    if conn is None:
        c.commit(); c.close()


def username_taken(username):
    c = db(); r = c.execute("select 1 from users where username=? collate nocase", (username,)).fetchone(); c.close(); return bool(r)


def _tokhash(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def login(username, password):
    c = db(); r = c.execute("select * from users where username=? collate nocase order by username=? desc", (username, username)).fetchone()
    if not r or not hmac.compare_digest(_hash(password, r["salt"]), r["pw"]):
        c.close(); return None
    if r["status"] == "rejected":
        c.close(); return "rejected"
    tok = secrets.token_urlsafe(24)
    c.execute("delete from sessions where expires < ?", (time.time(),))
    c.execute("insert into sessions values(?,?,?)", (_tokhash(tok), r["username"], time.time() + SESSION_HOURS * 3600))
    c.commit(); c.close()
    return tok, r["username"], _effective(r["role"], r["status"]), r["role"], r["status"]


def _effective(role, status):
    """The role the server acts on. An authority account that an administrator has not approved (yet, or any more) is treated as a
    resident, so every route that needs an authority (publish rainfall, send or close alerts) stays closed to it."""
    return "resident" if role == "authority" and status != "active" else role


def who(token):
    """Sessions live in the database (they survive a restart) and the role is read fresh,
    so an administrator's change of role or removal of an account takes effect at once."""
    if not token:
        return None
    c = db()
    r = c.execute("select u.username, u.role, u.status, s.expires from sessions s join users u on u.username = s.username where s.tok=?",
                  (_tokhash(token),)).fetchone()
    if r and r["expires"] < time.time():
        c.execute("delete from sessions where tok=?", (_tokhash(token),)); c.commit(); r = None
    c.close()
    if r and r["status"] == "rejected": return None
    return dict(username=r["username"], role=_effective(r["role"], r["status"]), account_role=r["role"], status=r["status"]) if r else None


def logout(token):
    c = db(); c.execute("delete from sessions where tok=?", (_tokhash(token),)); c.commit(); c.close()


def default_password_users():
    """Accounts that still use the built-in demo passwords."""
    c = db(); out = []
    for u, p in DEFAULT_LOGINS.items():
        r = c.execute("select salt, pw from users where username=?", (u,)).fetchone()
        if r and hmac.compare_digest(_hash(p, r["salt"]), r["pw"]): out.append(u)
    c.close(); return out


def alert_exists(alert_id):
    c = db(); r = c.execute("select 1 from alerts where id=?", (alert_id,)).fetchone(); c.close(); return bool(r)


def log(who_, action, detail=""):
    c = db(); c.execute("insert into audit(at,who,action,detail) values(?,?,?,?)", (now(), who_, action, detail[:300])); c.commit(); c.close()


def publish_rain(day, r1, r3, r7, r15, by):
    c = db(); c.execute("insert into rain(day,r1,r3,r7,r15,by,at) values(?,?,?,?,?,?,?)", (day, r1, r3, r7, r15, by, now())); c.commit(); c.close()


def current_rain():
    c = db(); r = c.execute("select * from rain order by id desc limit 1").fetchone(); c.close()
    return dict(r) if r else None


def add_alert(by, level, title, message, place, lat, lon, radius_km=5):
    c = db(); cur = c.execute("insert into alerts(at,by,level,title,message,place,lat,lon,radius_km) values(?,?,?,?,?,?,?,?,?)",
                              (now(), by, level, title, message, place, lat, lon, radius_km))
    c.commit(); i = cur.lastrowid; c.close(); return i


def list_alerts(username=None):
    c = db(); rows = [dict(r) for r in c.execute("select * from alerts order by id desc limit 100")]
    for r in rows:
        r["acks"] = c.execute("select count(*) from acks where alert_id=?", (r["id"],)).fetchone()[0]
        r["acked_by_me"] = bool(username and c.execute("select 1 from acks where alert_id=? and username=?", (r["id"], username)).fetchone())
    c.close(); return rows


def ack(alert_id, username):
    c = db(); c.execute("insert or ignore into acks values(?,?,?)", (alert_id, username, now())); c.commit(); c.close()


def close_alert(alert_id):
    c = db(); c.execute("update alerts set status='closed' where id=?", (alert_id,)); c.commit(); c.close()


def users():
    c = db(); r = [dict(x) for x in c.execute("select username, role, created, status, note from users order by (status='pending') desc, username")]; c.close(); return r


def set_role(username, role):
    """An administrator who sets a role is approving it, so the account becomes active."""
    c = db(); c.execute("update users set role=?, status='active' where username=?", (role, username)); c.commit(); c.close()


def set_status(username, status):
    c = db(); c.execute("update users set status=? where username=?", (status, username))
    if status == "rejected": c.execute("delete from sessions where username=?", (username,))
    c.commit(); c.close()


def get_user(username):
    c = db(); r = c.execute("select username, role, status, note from users where username=? collate nocase", (username,)).fetchone(); c.close(); return dict(r) if r else None


def audit(n=100):
    c = db(); r = [dict(x) for x in c.execute("select at, who, action, detail from audit order by id desc limit ?", (n,))]; c.close(); return r


# ---------------- who gets which alert
LEVELS = ("Info", "Moderate", "High", "Critical")


def subscriptions(username):
    c = db(); r = [dict(x) for x in c.execute("select place, lat, lon, radius_km from subs where username=? order by place", (username,))]; c.close(); return r


def add_sub(username, place, lat, lon, radius_km):
    c = db(); c.execute("insert or replace into subs values(?,?,?,?,?)", (username, place, lat, lon, radius_km)); c.commit(); c.close()


def remove_sub(username, place):
    c = db(); c.execute("delete from subs where username=? and place=?", (username, place)); c.commit(); c.close()


def min_level(username):
    c = db(); r = c.execute("select min_level from prefs where username=?", (username,)).fetchone(); c.close(); return r[0] if r else "Info"


def set_min_level(username, level):
    c = db(); c.execute("insert or replace into prefs values(?,?)", (username, level)); c.commit(); c.close()


def subscriber_count(lat, lon, radius_km):
    """How many residents have an area that an alert centred here would reach."""
    from .places import km
    c = db(); rows = c.execute("select distinct username, lat, lon, radius_km from subs").fetchall(); c.close()
    return len({r["username"] for r in rows if lat is None or km(lat, lon, r["lat"], r["lon"]) <= radius_km + r["radius_km"]})


# ---------------- automatic rainfall readings (kept apart from the rainfall an authority has reviewed and published)
def save_obs(as_of, totals, daily, stations, outlook, source):
    import json
    c = db(); c.execute("insert into rain_obs(fetched,as_of,r1,r3,r7,r15,daily,stations,outlook,source) values(?,?,?,?,?,?,?,?,?,?)",
                        (now(), as_of, totals["r1"], totals["r3"], totals["r7"], totals["r15"], json.dumps(daily), json.dumps(stations), json.dumps(outlook), source))
    c.execute("delete from rain_obs where id not in (select id from rain_obs order by id desc limit 200)"); c.commit(); c.close()


def latest_obs():
    import json
    c = db(); r = c.execute("select * from rain_obs order by id desc limit 1").fetchone(); c.close()
    if not r: return None
    d = dict(r)
    for k in ("daily", "stations", "outlook"): d[k] = json.loads(d[k])
    return d


def rain_history(n=30):
    c = db(); r = [dict(x) for x in c.execute("select day, r1, r3, r7, r15, by, at from rain order by id desc limit ?", (n,))]; c.close(); return r
