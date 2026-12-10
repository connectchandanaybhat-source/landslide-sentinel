"""The assistant. It answers ONLY from this app's own data (terrain rating, rainfall status, alerts, mapped landslides).

Two modes, same facts:
  * With the environment variable ANTHROPIC_API_KEY set, the facts are given to a Claude model, which writes the reply
    (and answers in the language the person writes in, for example Malayalam).
  * Without a key (or if the call fails), a built-in rule-based answerer replies in English, so the app works offline.
It never gives an official warning. Emergencies always get "call 112" first.
"""
import json, os, re, urllib.request
from dataclasses import dataclass, field
from . import places as PL

MODEL = os.environ.get("SENTINEL_AI_MODEL", "claude-sonnet-5-5")
EMERGENCY = re.compile(r"\b(emergency|trapped|help me|rescue|evacuat\w*|collapsing|mudslide happening|landslide (is )?(happening|now)|buried|injured|sos)\b", re.I)
SUGGEST = ["Is it safe in Meppadi right now?", "What does Watch or Warning mean?", "Any alerts for my area?", "What should I do in a landslide risk?"]


@dataclass
class Context:
    geo: object; rain: object; effective: object; risk_level: object; advice: dict
    alerts: list = field(default_factory=list); user: dict = None; focus: tuple = None


def _place_in(text):
    t = text.lower()
    for n, la, lo in sorted(PL.PLACES, key=lambda p: -len(p[0])):
        if n.lower() in t: return n, la, lo
    return None


def _spot(ctx, lat, lon, name):
    """Plain facts about one spot, or None if outside the study area."""
    p = ctx.geo.point(lat, lon)
    if not p: return None
    e = ctx.effective(lat, lon); rain = e["state"] if e and e["state"] in ("Normal", "Watch", "Warning") else None
    risk = ctx.risk_level(p["sus_class"], ["Normal", "Watch", "Warning"].index(rain)) if rain else None
    h = p["history"]
    return dict(place=name, ground_rating=p["sus_name"], rain_status=rain, rain_source=e and e["source"], rain_old=bool(e and e["stale"]), higher_reading_exists=bool(e and e.get("hidden_risk")), combined_risk=risk,
                elevation_m=p["terrain"]["elevation_m"], slope_deg=p["terrain"]["slope_deg"],
                top_reasons=[f"{f['factor']} ({'raises' if f['effect'] > 0 else 'lowers'} the rating)" for f in p["factors"][:3]],
                mapped_landslides_within_1km=h["within_1km"], mapped_landslides_within_3km=h["within_3km"], nearest_landslide_m=h["nearest_m"],
                what_to_do=ctx.advice.get(risk) if risk else None)


def facts(ctx, msg):
    """Collect what the app knows that is relevant to this question."""
    f = {"rain_now": None, "alerts": [dict(level=a["level"], title=a["title"], message=a["message"], place=a["place"] or "whole district") for a in ctx.alerts[:5]]}
    e = ctx.effective()
    if e: f["rain_now"] = dict(state=e["state"], source=e["source"], old=e["stale"], higher_reading_exists=e.get("hidden_risk"), hours_old=e.get("age_hours"), why=e.get("why"), trend=e.get("trend"),
                               totals_mm={f"{w['days']}_day": w["mm"] for w in e["windows"]})
    pl = _place_in(msg)
    if pl: f["spot"] = _spot(ctx, pl[1], pl[2], pl[0])
    elif ctx.focus: f["spot"] = _spot(ctx, ctx.focus[0], ctx.focus[1], "the spot selected on the map")
    return f


# ------------------------------------------------------------------ Claude mode
SYSTEM = ("You are the assistant inside Landslide Sentinel, a decision-support app for Wayanad, Kerala. Answer ONLY from the FACTS provided. "
          "If the facts do not contain the answer, say so plainly and suggest checking the map or the Rainfall page. Never invent numbers, places or alerts. "
          "You are NOT an official warning system: for official warnings point to the Kerala State Disaster Management Authority and IMD; in any emergency say to call 112 first. "
          "Ground rating (Low, Medium, High) comes from terrain; rain status (Normal, Watch, Warning) compares recent rain with 2015-2025 history; the combined risk is Low, Moderate, High or Critical. "
          "Watch and Warning are percentile bands, not proven landslide thresholds. 'automatic' rain readings are not reviewed by an authority. "
          "Write short, plain sentences for non-experts. Reply in the language the person writes in.")


def _llm(msg, hist, ctx):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key: return None
    body = {"model": MODEL, "max_tokens": 600, "system": SYSTEM + "\n\nFACTS (JSON):\n" + json.dumps(facts(ctx, msg), default=str),
            "messages": [{"role": h["role"], "content": h["text"]} for h in hist] + [{"role": "user", "content": msg}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(),
                                 {"content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return "".join(b.get("text", "") for b in json.load(r)["content"]).strip() or None
    except Exception:
        return None


# ------------------------------------------------------------------ offline mode
def _risk_text(s):
    if s is None: return "That spot is outside the study area, so I cannot give an estimate there."
    t = f"{s['place']}: the ground is rated {s['ground_rating'].lower()} (elevation {s['elevation_m']} m, slope {s['slope_deg']}°)."
    if s["combined_risk"]:
        src = {"official": "published by an authority", "automatic": "from an automatic, unreviewed reading", "scenario": "a scenario"}.get(s["rain_source"], "")
        t += f" With rain status {s['rain_status'].lower()} ({src}{', but old' if s['rain_old'] else ''}), the combined risk is {s['combined_risk']}."
        if s["what_to_do"]: t += " " + s["what_to_do"]
    else: t += " No rainfall status is available right now, so I can only give the ground rating."
    t += f" {s['mapped_landslides_within_3km']} mapped landslides lie within 3 km; the closest is {s['nearest_landslide_m']} m away."
    return t


def offline(msg, hist, ctx):
    m = msg.lower(); f = facts(ctx, msg); spot = f.get("spot"); rn = f["rain_now"]
    if EMERGENCY.search(msg):
        return ("If you or someone near you is in danger, call 112 now and move away from steep slopes, cuttings and streams. "
                "Do not wait for this app. Follow instructions from the authorities.")
    if re.search(r"\b(watch|warning|normal|percentile|band|mean)\b", m) and re.search(r"what|mean|explain|differen", m):
        return ("Rain status compares recent rain (1, 3, 7 and 15 days) with what really fell in Wayanad in June to September of 2015 to 2025. "
                "Watch means the rain is in the top 10% of those periods; Warning means the top 3%. These are bands of unusual rain, not proven landslide thresholds. "
                "The combined risk (Low, Moderate, High, Critical) mixes this with how landslide-prone the ground is.")
    if re.search(r"\b(alert|notification|notice)s?\b", m):
        if not f["alerts"]: return "There are no active alerts for your area at the moment. You can choose the places you follow on the Alerts page."
        return "Active alerts for you: " + " ".join(f"[{a['level']}] {a['title']} ({a['place']}): {a['message']}" for a in f["alerts"][:3])
    if re.search(r"\b(rain|rainfall|raining|monsoon|weather|forecast)\b", m) and not spot:
        if not rn: return "No rainfall status is available yet. An authority can publish one, or the automatic reading will fill in when the server can reach the weather service."
        src = "published by an authority" if rn["source"] == "official" else "an automatic reading that has not been reviewed"
        return (f"The rain status is {rn['state']} ({src}{', and it is old, so it may not show the rain falling now' if rn['old'] else ''}). {rn['why'] or ''} "
                + ("Another reading shows heavier rain than this one, so do not assume it is calm. " if rn.get("higher_reading_exists") else "")
                + (f"The last 3 days are {rn['trend']} compared with the 3 days before. " if rn.get("trend") else "") + "See the Rainfall page for the 15-day chart.")
    if re.search(r"\b(what (should|do) i do|safety|safe|evacuat|prepare|advice|precaution)\b", m) and not spot:
        return ("In a High or Critical situation: stay away from steep slopes, road cuttings and stream banks; know your nearest safe place; "
                "keep a torch, phone charge and documents ready; follow the authorities; call 112 in an emergency. "
                "Ask me about a place, for example 'Is it safe in Meppadi?', for advice for that spot.")
    if spot or re.search(r"\b(risk|safe|danger|landslide|slope|steep|here|this)\b", m):
        if spot: return _risk_text(spot)
        return "Tell me a place (for example Meppadi or Chooralmala) or click a spot on the map and press 'Ask about this spot'."
    if re.search(r"\b(how|work|model|accurate|reliable|trust)\b", m):
        return ("The app rates the ground with a model trained on 280 real mapped Wayanad landslides (spatial test AUC about 0.74, clearly better than guessing but far from perfect), "
                "rates the rain against 2015-2025 history, and combines both. It is decision support, not an official warning.")
    return "I can answer about the risk at a place, today's rain status, alerts for your area, and what to do. Try: 'Is it safe in Meppadi right now?'"


def answer(msg, hist, ctx):
    if EMERGENCY.search(msg):   # emergencies are never delegated: the fixed, safe reply comes first
        return dict(reply=offline(msg, hist, ctx), mode="offline", suggestions=[])
    r = _llm(msg, hist, ctx)
    if r: return dict(reply=r, mode="claude", suggestions=[])
    return dict(reply=offline(msg, hist, ctx), mode="offline", suggestions=SUGGEST[:3])
