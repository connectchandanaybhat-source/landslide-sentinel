"""The 'when' part: how unusual is the rain?

Compares 1-, 3-, 7- and 15-day rainfall totals with the real Wayanad history (IMD 0.25 degree data,
2015-2025, June-September). Watch = at or above the 90th percentile in any window; Warning = 97th.
These are percentile bands, NOT validated landslide thresholds (see the About page).

2026: data/rain_2026_demo.csv (if present) adds DEMONSTRATION rainfall for 2026. It can be replayed and viewed by year,
but it is never used to work out the Watch/Warning cut-offs, which stay based on the real 2015-2025 record.
"""
import os
import numpy as np, pandas as pd

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
WINDOWS = (1, 3, 7, 15)
WATCH_PCT, WARN_PCT = 90, 97
STATES = ["Normal", "Watch", "Warning"]


class Rain:
    def __init__(self):
        real = pd.read_csv(os.path.join(DATA, "rain_daily.csv"), index_col=0, parse_dates=True)["mm"]
        s, self.demo_from = real, None
        demo_file = os.path.join(DATA, "rain_2026_demo.csv")
        if os.path.exists(demo_file):   # demonstration days for 2026, appended after the real record
            d = pd.read_csv(demo_file, index_col=0, parse_dates=True)["mm"]
            d = d[d.index > real.index.max()]
            if len(d): s = pd.concat([real, d]); self.demo_from = d.index.min()
        self.series = s
        self.roll = {k: s.rolling(k, min_periods=k).sum() for k in WINDOWS}
        self.ref = {}
        for k, r in self.roll.items():   # the reference (and so the cut-offs) uses the REAL years only
            j = r[(r.index.month >= 6) & (r.index.month <= 9) & (r.index <= real.index.max())].dropna()
            self.ref[k] = np.sort(j.values)
        self.cut = {k: {p: float(np.quantile(self.ref[k], p / 100)) for p in (WATCH_PCT, WARN_PCT)} for k in WINDOWS}
        self.first, self.last = s.dropna().index.min().date(), s.dropna().index.max().date()
        self.real_last = real.dropna().index.max().date()

    def is_demo(self, date):
        """True if this date lies in the demonstration part of the series."""
        return self.demo_from is not None and pd.Timestamp(date) >= self.demo_from

    def pct(self, k, mm):
        return float(100.0 * np.searchsorted(self.ref[k], mm, side="right") / len(self.ref[k]))

    def evaluate(self, mm):
        """mm: dict {1: x, 3: x, 7: x, 15: x}; missing windows may be None."""
        rows, worst = [], 0
        for k in WINDOWS:
            v = mm.get(k)
            if v is None:
                rows.append(dict(days=k, mm=None, pct=None, watch_mm=round(self.cut[k][WATCH_PCT], 1),
                                 warn_mm=round(self.cut[k][WARN_PCT], 1), state=None)); continue
            p = self.pct(k, v); st = 2 if p >= WARN_PCT else 1 if p >= WATCH_PCT else 0
            worst = max(worst, st)
            rows.append(dict(days=k, mm=round(float(v), 1), pct=round(p, 1), watch_mm=round(self.cut[k][WATCH_PCT], 1),
                             warn_mm=round(self.cut[k][WARN_PCT], 1), state=STATES[st]))
        given = [r for r in rows if r["mm"] is not None]
        if not given:
            return dict(state="Unknown", windows=rows, why="No rainfall values entered.")
        top = max(given, key=lambda r: r["pct"])
        why = f"The {top['days']}-day total ({top['mm']} mm) is higher than {top['pct']:.0f}% of June-September periods in 2015-2025."
        return dict(state=STATES[worst], windows=rows, why=why)

    def ending(self, date):
        """Windows that end on a past date, taken from the real series (None if data is missing)."""
        d = pd.Timestamp(date)
        if d not in self.series.index:
            return None
        out = {k: (None if np.isnan(self.roll[k].get(d, np.nan)) else float(self.roll[k][d])) for k in WINDOWS}
        return None if all(v is None for v in out.values()) else out

    def notable(self):
        """A short list of real past days worth replaying."""
        s3 = self.roll[3]; items = []
        for y in sorted(set(self.series.dropna().index.year)):
            sy = s3[s3.index.year == y].dropna()
            if len(sy):
                d = sy.idxmax(); items.append((d.date().isoformat(), f"Wettest 3 days of {y}" + (" (demo data)" if self.is_demo(d) else "")))
        extra = [("2024-07-30", "30 July 2024 (Mundakkai and Chooralmala landslides)"),
                 ("2017-06-27", "27 June 2017 (landslide on Highway 766)")]
        have = {d for d, _ in items}
        for d, t in extra:
            if pd.Timestamp(d) in self.series.index and d not in have:
                items.append((d, t))
        items.sort()
        out = []
        for d, t in items:
            w = self.ending(d)
            if w:
                out.append(dict(date=d, label=t, state=self.evaluate(w)["state"], demo=self.is_demo(d)))
        return out

    def state_on(self, date):
        """Watch/Warning/Normal for the windows ending on one date (None if the record is incomplete)."""
        w = self.ending(date)
        return self.evaluate(w)["state"] if w else None

    def year_summary(self, year):
        """Monthly totals for one year next to the 2015-2025 monthly average, the wettest days, and how many
        June-September days would have been rated Watch or Warning. None if the year has no data."""
        s = self.series[self.series.index.year == year].dropna()
        if s.empty: return None
        real = self.series[(self.series.index <= pd.Timestamp(self.real_last)) & self.series.notna()]
        real = real[real.index.year != year]
        months = []
        for m in range(1, 13):
            sm = s[s.index.month == m]
            hist = [real[(real.index.year == y) & (real.index.month == m)].sum() for y in sorted(set(real.index.year))]
            months.append(dict(month=m, mm=None if sm.empty else round(float(sm.sum()), 1), days=int(len(sm)),
                               avg=round(float(np.mean(hist)), 1) if hist else None))
        top = s.sort_values(ascending=False).head(5)
        wet = [dict(date=d.date().isoformat(), mm=round(float(v), 1), state=self.state_on(d)) for d, v in top.items()]
        n = dict(Normal=0, Watch=0, Warning=0)
        for d in s.index[(s.index.month >= 6) & (s.index.month <= 9)]:
            st = self.state_on(d)
            if st: n[st] += 1
        return dict(year=year, demo=self.is_demo(s.index[0]) or self.is_demo(s.index[-1]), total_mm=round(float(s.sum()), 1),
                    days=int(len(s)), first=s.index[0].date().isoformat(), last=s.index[-1].date().isoformat(), months=months, wettest_days=wet,
                    monsoon_days=n, wettest_3day=self.notable_for(year))

    def notable_for(self, year):
        s3 = self.roll[3]; sy = s3[s3.index.year == year].dropna()
        if sy.empty: return None
        d = sy.idxmax(); return dict(date=d.date().isoformat(), mm=round(float(sy.max()), 1), state=self.state_on(d))
