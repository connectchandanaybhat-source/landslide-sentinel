"""Makes data/rain_2026_demo.csv: DEMONSTRATION rainfall for 2026 (1 Jan to 8 Dec).

It is NOT measured data. Each week of 2026 copies the same calendar week from a randomly chosen real year (2015-2025,
2020 excluded because it is missing), so the seasons and the spell lengths look like Wayanad. Two wet spells are then
added on purpose so the replay shows a Watch case and a Warning case. Replace the file with real IMD values (same two
columns: date,mm) when they are available; nothing else needs to change. Run:  python build/make_demo_2026.py
"""
import os, numpy as np, pandas as pd
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
real = pd.read_csv(os.path.join(ROOT, "data", "rain_daily.csv"), index_col=0, parse_dates=True)["mm"]
rng = np.random.default_rng(2026)
years = [y for y in range(2015, 2026) if y != 2020]
days = pd.date_range("2026-01-01", "2026-12-08")
vals = []
for start in range(0, len(days), 7):
    y = int(rng.choice(years))
    for d in days[start:start + 7]:
        src = pd.Timestamp(year=y, month=d.month, day=d.day)
        vals.append(float(real.get(src, 0.0)))
s = pd.Series(vals, index=days)
# two designed spells (monsoon): a Watch-level one in late June, a Warning-level one at the end of July
for d0, spell in (("2026-06-24", [22, 41, 58, 47, 30]), ("2026-07-28", [38, 72, 118, 131, 84, 55])):
    for i, v in enumerate(spell): s[pd.Timestamp(d0) + pd.Timedelta(days=i)] = float(v)
out = s.round(1).rename("mm"); out.index.name = "date"
out.to_csv(os.path.join(ROOT, "data", "rain_2026_demo.csv"))
print("wrote data/rain_2026_demo.csv:", len(out), "days, total", round(out.sum()), "mm")
