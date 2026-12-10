"""PDF reports (ReportLab): one for a clicked spot, one for the rainfall page. Pure functions: data in, PDF bytes out."""
import io
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Rect, String, Line
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether, PageBreak

INK, INK2, RAIN, LINE, MIST = colors.HexColor("#14242e"), colors.HexColor("#44596a"), colors.HexColor("#1f6f78"), colors.HexColor("#cfdad8"), colors.HexColor("#edf2f1")
LEVEL = {"Low": "#5a9367", "Moderate": "#e3b341", "High": "#e07a2d", "Critical": "#a3162f", "Medium": "#e3b341",
         "Normal": "#5a9367", "Watch": "#e3b341", "Warning": "#a3162f", "Info": "#3b5f8a", "Unknown": "#8899a6"}
DISCLAIMER = ("Landslide Sentinel is decision support, not an official warning. Follow the Kerala State Disaster Management Authority and "
              "the India Meteorological Department. In an emergency call 112.")
W, H = A4

S = {
    "title": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=INK, spaceAfter=2),
    "sub": ParagraphStyle("s", fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK2),
    "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=RAIN, spaceBefore=12, spaceAfter=4),
    "p": ParagraphStyle("p", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=INK, alignment=TA_LEFT),
    "small": ParagraphStyle("sm", fontName="Helvetica", fontSize=8.2, leading=11, textColor=INK2),
    "cell": ParagraphStyle("c", fontName="Helvetica", fontSize=8.8, leading=11.5, textColor=INK),
    "cellb": ParagraphStyle("cb", fontName="Helvetica-Bold", fontSize=8.8, leading=11.5, textColor=INK),
    "big": ParagraphStyle("b", fontName="Helvetica-Bold", fontSize=24, leading=28, textColor=colors.white),
    "bigs": ParagraphStyle("bs", fontName="Helvetica", fontSize=9, leading=12, textColor=colors.white),
}


def esc(x):
    return str(x if x is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _doc(title, subtitle, demo):
    buf = io.BytesIO()

    def frame(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#102a33")); canvas.rect(0, H - 16 * mm, W, 16 * mm, stroke=0, fill=1)
        canvas.setFillColor(RAIN); canvas.rect(0, H - 17 * mm, W, 1 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white); canvas.setFont("Helvetica-Bold", 12); canvas.drawString(18 * mm, H - 10.5 * mm, "Landslide Sentinel")
        canvas.setFont("Helvetica", 9); canvas.drawRightString(W - 18 * mm, H - 10.5 * mm, "Wayanad landslide risk report")
        canvas.setFillColor(INK2); canvas.setFont("Helvetica", 7.5)
        canvas.drawString(18 * mm, 11 * mm, ("Includes DEMONSTRATION data. " if demo else "") + "Decision support, not an official warning. In an emergency call 112.")
        canvas.drawRightString(W - 18 * mm, 11 * mm, f"Page {doc.page}")
        canvas.setStrokeColor(LINE); canvas.line(18 * mm, 15 * mm, W - 18 * mm, 15 * mm)
        canvas.restoreState()
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=24 * mm, bottomMargin=20 * mm, title=title, author="Landslide Sentinel", subject=subtitle)
    doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")], onPage=frame)])
    return doc, buf


def _tbl(rows, widths, head=True, zebra=True, extra=()):
    t = Table(rows, colWidths=widths, repeatRows=1 if head else 0, hAlign="LEFT")
    st = [("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.8), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
          ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE)]
    if head: st += [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("TEXTCOLOR", (0, 0), (-1, 0), INK2), ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK2)]
    t.setStyle(TableStyle(st + list(extra))); return t


def _badge_cells(rows, col):
    """Table-style commands that colour the text of a status column."""
    out = []
    for i, r in enumerate(rows):
        if i and str(r[col]) in LEVEL:
            out += [("TEXTCOLOR", (col, i), (col, i), colors.HexColor(LEVEL[str(r[col])])), ("FONTNAME", (col, i), (col, i), "Helvetica-Bold")]
    return out


def _verdict(title, big, small, colour):
    t = Table([[Paragraph(esc(title), S["bigs"])], [Paragraph(esc(big), S["big"])], [Paragraph(esc(small), S["bigs"])]], colWidths=[W - 36 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(colour)), ("LEFTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (0, 0), 8),
                           ("BOTTOMPADDING", (0, -1), (-1, -1), 9), ("TOPPADDING", (0, 1), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -2), 1)]))
    return t


def _facts(items):
    cells = [[Paragraph(f"<font size=15 name=Helvetica-Bold>{esc(v)}</font><br/><font size=7.8 color='#44596a'>{esc(k)}</font>", S["p"]) for k, v in items]]
    t = Table(cells, colWidths=[(W - 36 * mm) / len(items)] * len(items))
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE), ("BACKGROUND", (0, 0), (-1, -1), MIST),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def _note(text, colour="#e3b341"):
    t = Table([[Paragraph(text, S["small"])]], colWidths=[W - 36 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), MIST), ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(colour)), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t


def _bars(values, labels, width, height, colour="#1f6f78", marks=None, ref=None, tick_every=1):
    """Small bar chart. values: list of numbers (None = no data). ref: optional second series drawn as dots/line."""
    d = Drawing(width, height); pad_l, pad_b, pad_t = 26, 16, 6
    top = max([v for v in list(values) + list(ref or []) if v is not None] + [10]) * 1.1
    ch = height - pad_b - pad_t; cw = width - pad_l - 4; n = len(values); bw = cw / n
    for k in range(5):
        y = pad_b + ch * k / 4
        d.add(Line(pad_l, y, width - 4, y, strokeColor=LINE, strokeWidth=.4)); d.add(String(pad_l - 3, y - 2.5, f"{top * k / 4:.0f}", fontSize=6.5, fillColor=INK2, textAnchor="end"))
    for i, v in enumerate(values):
        x = pad_l + i * bw
        if v is not None:
            c = colors.HexColor((marks or {}).get(i, colour)); h = ch * v / top
            d.add(Rect(x + bw * .12, pad_b, bw * .76, max(h, .6), fillColor=c, strokeColor=None))
        if i % tick_every == 0: d.add(String(x + bw / 2, 5, labels[i], fontSize=6.5, fillColor=INK2, textAnchor="middle"))
    if ref:
        pts = [(pad_l + i * bw + bw / 2, pad_b + ch * r / top) for i, r in enumerate(ref) if r is not None]
        for a, b in zip(pts, pts[1:]): d.add(Line(a[0], a[1], b[0], b[1], strokeColor=INK, strokeWidth=1.1))
        for x, y in pts: d.add(Rect(x - 1.5, y - 1.5, 3, 3, fillColor=INK, strokeColor=None))
    return d


def _ago(h):
    return "less than an hour ago" if h < 1 else f"{round(h)} hours ago" if h < 48 else f"{round(h / 24)} days ago"


# ------------------------------------------------------------------ report for one spot
def point_pdf(r, rain_label, demo=False, matrix=None, names=None):
    """r: the dict that /api/point returns for a spot inside the study area. matrix: 3x3 list [ground][rain] of combined levels."""
    loc = r.get("location") or {}; name = loc.get("name") or "Selected spot"
    gen = datetime.now().strftime("%d %B %Y, %H:%M")
    doc, buf = _doc(f"Landslide Sentinel report: {name}", "Spot report", demo)
    el = [Paragraph(esc(name), S["title"]),
          Paragraph(f"{r['lat']:.5f}, {r['lon']:.5f}" + (f" · {esc(loc['detail'])}" if loc.get("detail") else "") + f" · Generated {gen}", S["sub"]), Spacer(1, 8)]
    risk = r.get("risk")
    if risk:
        el.append(_verdict("Combined risk level", risk, f"Ground {r['sus_name'].lower()} + rain {r['rain']['state'].lower()}" + (" (scenario)" if r["rain"].get("source") == "scenario" else ""), LEVEL[risk]))
    else:
        el.append(_verdict("Terrain only", f"Ground rating {r['sus_name'].lower()}", "The combined risk needs a rainfall status.", "#6b7f8c"))
    el += [Paragraph("Recommended safety action", S["h"]), _note(esc(r.get("advice") or "No combined risk yet. Keep an eye on official rainfall updates and alerts for your area."), LEVEL.get(risk, "#3b5f8a"))]
    if r.get("alerts_here"):
        el += [Paragraph("Active alerts for this spot", S["h"]),
               _tbl([["Level", "Alert"]] + [[a["level"], Paragraph(esc(a["title"]), S["cell"])] for a in r["alerts_here"]], [24 * mm, W - 60 * mm], extra=_badge_cells([["Level"]] + [[a["level"]] for a in r["alerts_here"]], 0))]
    t = r["terrain"]
    el += [Paragraph("The ground here", S["h"]),
           _facts([("Elevation", f"{t['elevation_m']} m"), ("Slope angle", f"{t['slope_deg']}°"), ("Susceptibility", r["sus_name"]), ("Rank in study area", f"top {100 - r['rank']}%")]),
           Spacer(1, 4), Paragraph(f"Susceptibility score {r['score']}, higher than {r['rank']}% of the study area. It is a ranking, not a probability. Local relief is {t['relief_m']} m.", S["small"])]
    rows = [["Factor", "Here", "Typical", "Effect on score"]]
    for f in r["factors"][:3]:
        u = "" if not f.get("unit") else ("°" if f["unit"] == "°" else " " + f["unit"])
        rows.append([Paragraph(f"<b>{esc(f['factor'])}</b><br/><font size=7.5 color='#44596a'>{esc(f['meaning'])}</font>", S["cell"]),
                     "n/a" if f["value"] is None else f"{f['value']:.1f}{u}", "n/a" if f["typical"] is None else f"{f['typical']:.1f}{u}",
                     f"{'raises' if f['effect'] > 0 else 'lowers'} ({f['effect']:+.2f})"])
    el += [Spacer(1, 6), Paragraph("The three biggest reasons for the ground rating", S["small"]), Spacer(1, 2), _tbl(rows, [62 * mm, 28 * mm, 28 * mm, W - 36 * mm - 118 * mm])]
    el.append(Paragraph("Current rainfall status", S["h"]))
    rn = r.get("rain")
    if not rn:
        el.append(Paragraph("No rainfall status is available yet.", S["p"]))
    else:
        src = {"scenario": "Scenario chosen by the viewer (not real rain)", "official": f"Published by {rn.get('by')}", "automatic": ("DEMO automatic reading, not real measurements" if rn.get("demo") else "Automatic reading, not reviewed")}.get(rn.get("source"), "")
        el.append(Paragraph(f"<b>{esc(rn['state'])}</b>. {esc(src)}" + (f", weather point {esc(rn['station'])}" if rn.get("station") else "") + (" <b>(old)</b>" if rn.get("stale") else "") + ".", S["p"]))
        if rn.get("why"): el.append(Paragraph(esc(rn["why"]), S["small"]))
        ws = [w for w in (rn.get("windows") or []) if w.get("mm") is not None]
        if ws:
            rows = [["Period", "Rain (mm)", "Higher than", "Watch from", "Warning from", "Status"]] + [[f"{w['days']}-day", f"{w['mm']}", f"{w['pct']:.0f}% of monsoon periods", f"{w['watch_mm']} mm", f"{w['warn_mm']} mm", w["state"]] for w in ws]
            el += [Spacer(1, 4), _tbl(rows, [20 * mm, 22 * mm, 46 * mm, 24 * mm, 26 * mm, 24 * mm], extra=_badge_cells(rows, 5))]
    if matrix:
        names = names or ["Normal", "Watch", "Warning"]; gl = ["Low", "Medium", "High"]
        ri = names.index(rn["state"]) if rn and rn.get("state") in names else -1
        rows = [[""] + [f"Rain {n.lower()}" for n in names]] + [[f"Ground {g.lower()}"] + list(matrix[i]) for i, g in enumerate(gl)]
        ex = []
        for i in range(3):
            for j in range(3):
                ex += [("BACKGROUND", (j + 1, i + 1), (j + 1, i + 1), colors.HexColor(LEVEL[matrix[i][j]])), ("TEXTCOLOR", (j + 1, i + 1), (j + 1, i + 1), INK if matrix[i][j] == "Moderate" else colors.white), ("ALIGN", (j + 1, i), (j + 1, i), "CENTER")]
        if ri >= 0 and r.get("sus_class"): ex += [("BOX", (ri + 1, r["sus_class"]), (ri + 1, r["sus_class"]), 2.2, INK)]
        el.append(KeepTogether([Paragraph("How ground and rain combine", S["h"]), _tbl(rows, [32 * mm, 32 * mm, 32 * mm, 32 * mm], zebra=False, extra=ex + [("LINEBELOW", (0, 1), (-1, -1), 1.5, colors.white), ("ALIGN", (1, 1), (-1, -1), "CENTER")]),
                                Paragraph("The outlined cell is this spot.", S["small"])]))
    h = r.get("history") or {}
    el.append(Paragraph("Nearby historical landslides", S["h"]))
    if h.get("closest"):
        rows = [["Distance", "Direction", "Year", "Type"]] + [[f"{x['distance_m']} m", x["direction"], str(x.get("year") or "unknown"), (x.get("kind") or "type unknown") + (", by a road" if x.get("near_road") else "")] for x in h["closest"]]
        yrs = ", ".join(f"{n} from {y}" for y, n in (h.get("years_within_3km") or {}).items())
        el += [Paragraph(f"{h.get('within_1km', 0)} mapped landslides within 1 km and {h.get('within_3km', 0)} within 3 km" + (f" ({esc(yrs)})" if yrs else "") + ". Source: Geological Survey of India inventory.", S["small"]), Spacer(1, 3), _tbl(rows, [26 * mm, 30 * mm, 24 * mm, W - 36 * mm - 80 * mm])]
    else:
        el.append(Paragraph("No mapped landslides are listed close to this spot.", S["p"]))
    el += [Spacer(1, 14), _note(esc(DISCLAIMER), "#5a9367")]
    doc.build(el); return buf.getvalue()


# ------------------------------------------------------------------ report for the rainfall page
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def rain_pdf(cur, official, auto, history, year, demo=False):
    gen = datetime.now().strftime("%d %B %Y, %H:%M")
    doc, buf = _doc("Landslide Sentinel rainfall report", "Rainfall report", demo)
    el = [Paragraph("Rainfall report", S["title"]), Paragraph(f"Wayanad · Generated {gen}", S["sub"]), Spacer(1, 8)]
    if cur:
        who = f"Published by {cur['by']}" if cur["source"] == "official" else ("DEMO automatic reading, not real measurements" if cur.get("demo") else "Automatic reading, not reviewed")
        el.append(_verdict("Rainfall status now", cur["state"], f"{who}{' (old)' if cur.get('stale') else ''} · for {cur['day']}, updated {_ago(cur['age_hours'])}", LEVEL.get(cur["state"], "#6b7f8c")))
        el += [Spacer(1, 5), Paragraph(esc(cur.get("why") or ""), S["p"])]
        if cur.get("hidden_risk"):
            o = next((x for x in cur.get("other_readings", []) if x["higher"]), None)
            if o: el += [Spacer(1, 3), _note(f"<b>Another reading shows heavier rain:</b> the {'published' if o['source'] == 'official' else 'automatic'} status is {esc(o['state'])}{' but is old' if o['stale'] else ''}.", "#a3162f")]
        ws = [w for w in cur.get("windows", []) if w.get("mm") is not None]
        if ws:
            rows = [["Period", "Rain (mm)", "Higher than", "Watch from", "Warning from", "Status"]] + [[f"{w['days']}-day", f"{w['mm']}", f"{w['pct']:.0f}% of monsoon periods", f"{w['watch_mm']} mm", f"{w['warn_mm']} mm", w["state"]] for w in ws]
            el += [Spacer(1, 5), _tbl(rows, [20 * mm, 22 * mm, 46 * mm, 24 * mm, 26 * mm, 24 * mm], extra=_badge_cells(rows, 5))]
    else:
        el.append(_note("No rainfall status yet. An authority can publish totals, or the automatic reading fills in when the weather service can be reached."))
    if auto:
        d = list(auto.get("daily") or []) + [dict(date=o["date"], mm=o["mm"] or 0) for o in (auto.get("outlook") or [])]
        if d:
            nd = len(auto["daily"]); marks = {i: "#8fb7bb" for i in range(nd, len(d))}
            el += [Paragraph("Last 15 days and 3-day forecast", S["h"]), _bars([x["mm"] for x in d], [x["date"][8:] for x in d], W - 36 * mm, 120, marks=marks),
                   Paragraph(f"Millimetres per day, averaged over six points in Wayanad. Light bars are the forecast (next 3 days: {auto.get('outlook_3day')} mm, which would be rated {esc(auto.get('outlook_state'))}). Trend: {esc(auto.get('trend'))}.", S["small"])]
        if auto.get("stations"):
            rows = [["Weather point", "1 d", "3 d", "7 d", "15 d", "Status"]] + [[s["name"], s["totals"]["r1"], s["totals"]["r3"], s["totals"]["r7"], s["totals"]["r15"], s["state"]] for s in auto["stations"]]
            el += [Paragraph("Rain by weather point (mm)", S["h"]), _tbl(rows, [50 * mm, 20 * mm, 20 * mm, 20 * mm, 20 * mm, 30 * mm], extra=_badge_cells(rows, 5) + [("ALIGN", (1, 0), (4, -1), "RIGHT")])]
    if history:
        rows = [["For", "1 d", "3 d", "7 d", "15 d", "Published by"]] + [[h["day"], h["r1"], h["r3"], h["r7"], h["r15"], h["by"]] for h in history]
        el += [Paragraph("Recent publications by authorities (mm)", S["h"]), _tbl(rows, [26 * mm, 18 * mm, 18 * mm, 18 * mm, 18 * mm, W - 36 * mm - 98 * mm], extra=[("ALIGN", (1, 0), (4, -1), "RIGHT")])]
    if year:
        tag = " (DEMONSTRATION data, not measured)" if year.get("demo") else ""
        el.append(PageBreak() if len(el) > 18 else Spacer(1, 2))
        el += [Paragraph(f"The year {year['year']}{tag}", S["h"]),
               _facts([("Total rain", f"{year['total_mm']:.0f} mm"), ("Days with data", str(year["days"])), ("Monsoon Watch days", str(year["monsoon_days"]["Watch"])), ("Monsoon Warning days", str(year["monsoon_days"]["Warning"]))]), Spacer(1, 6)]
        m = year["months"]
        el += [_bars([x["mm"] for x in m], MONTHS, W - 36 * mm, 130, ref=[x["avg"] for x in m]),
               Paragraph(f"Bars: monthly rain in {year['year']} (mm). Line: average for the same month in the other years of the 2015–2025 record. Data from {year['first']} to {year['last']}.", S["small"])]
        if year.get("wettest_days"):
            rows = [["Wettest days", "Rain (mm)", "Rated"]] + [[x["date"], x["mm"], x["state"] or ""] for x in year["wettest_days"]]
            el += [Spacer(1, 6), _tbl(rows, [50 * mm, 30 * mm, 30 * mm], extra=_badge_cells(rows, 2) + [("ALIGN", (1, 0), (1, -1), "RIGHT")])]
        if year.get("demo"):
            el += [Spacer(1, 6), _note("The 2026 rainfall in this report is demonstration data made from the patterns of the real 2015–2025 record. It was not measured. Replace <i>data/rain_2026_demo.csv</i> with IMD values to use real data.", "#e3b341")]
    el += [Spacer(1, 12), _note("Watch and Warning are percentile bands (90th and 97th) of June–September rain in 2015–2025 (IMD 0.25° data). They are not proven landslide thresholds. " + esc(DISCLAIMER), "#5a9367")]
    doc.build(el); return buf.getvalue()
