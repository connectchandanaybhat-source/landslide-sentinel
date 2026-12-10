"""Rebuild the data files in ../data from the raw files.

This is NOT needed to run the app: the finished files are already in ../data.
It is kept so that every number shown in the app can be traced and re-checked.

Expects these files in ../raw:
  N11E075.hgt, N11E076.hgt           SRTM 1 arc-second elevation tiles (unzipped)
  wayanad_inventory_clean.csv         282 Wayanad landslides extracted from the GSI inventory
  wayanad_daily_rain.csv              daily rainfall series built from IMD 0.25 degree data
  year_summary.csv                    yearly rainfall summary
  exp_cv_results.csv, exp_temporal_results.csv, exp_perm_importance_raw.csv   experiment outputs
"""
import json, os, sys, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
RAW = os.path.join(HERE, "..", "raw"); OUT = os.path.join(HERE, "..", "data")
import terrain as T
from scipy.spatial import Delaunay, cKDTree
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score

FEATS = ["dem", "slope", "relief", "tpi", "curv", "asp_sin", "asp_cos"]
STEP = 4  # grid spacing in SRTM pixels (about 120 m)

D = T.derive()
inv = pd.read_csv(os.path.join(RAW, "wayanad_inventory_clean.csv")).drop_duplicates(subset=["lat", "lon"]).reset_index(drop=True)
pts = inv[["lat", "lon"]].values
hull = Delaunay(pts)

# ---------- terrain grid for the study area (convex hull of the inventory)
lat_all = T.LAT0 - (np.arange(D["dem"].shape[0]) + D["r0"]) * T.RES
lon_all = T.LON0 + (np.arange(D["dem"].shape[1]) + D["c0"]) * T.RES
pad = 0.02
ri = np.where((lat_all <= pts[:, 0].max() + pad) & (lat_all >= pts[:, 0].min() - pad))[0][::STEP]
ci = np.where((lon_all >= pts[:, 1].min() - pad) & (lon_all <= pts[:, 1].max() + pad))[0][::STEP]
G = {k: D[k][np.ix_(ri, ci)] for k in FEATS}
glat, glon = lat_all[ri], lon_all[ci]
LA, LO = np.meshgrid(glat, glon, indexing="ij")
inside = hull.find_simplex(np.c_[LA.ravel(), LO.ravel()]) >= 0
mask = inside.reshape(LA.shape) & (G["dem"] > 0)
print("grid", LA.shape, "cells in study area", int(mask.sum()))
np.savez_compressed(os.path.join(OUT, "terrain_grid.npz"), lat=glat.astype("float32"), lon=glon.astype("float32"),
                    mask=mask, dem=G["dem"].astype("int16"), **{k: G[k].astype("float16") for k in FEATS if k != "dem"})

# ---------- training table: real landslides + random non-landslide points
def tree(p):
    return cKDTree(np.c_[p[:, 0] * 111000, p[:, 1] * 111000 * np.cos(np.radians(11.7))])
tP = tree(pts)

def negatives(n, rng):
    out = []
    while len(out) < n:
        la = rng.uniform(pts[:, 0].min(), pts[:, 0].max(), 4000); lo = rng.uniform(pts[:, 1].min(), pts[:, 1].max(), 4000)
        c = np.c_[la, lo]; c = c[hull.find_simplex(c) >= 0]
        d, _ = tP.query(np.c_[c[:, 0] * 111000, c[:, 1] * 111000 * np.cos(np.radians(11.7))]); c = c[d > 300]
        s = T.sample(D, c[:, 0], c[:, 1]); c = c[s["dem"] > 0]; out.extend(c.tolist())
    return np.array(out[:n])

neg = np.vstack([negatives(len(pts), np.random.default_rng(s)) for s in range(5)])
sp = pd.DataFrame(T.sample(D, pts[:, 0], pts[:, 1])); sn = pd.DataFrame(T.sample(D, neg[:, 0], neg[:, 1]))
tab = pd.concat([sp, sn], ignore_index=True)[FEATS]
tab.insert(0, "lon", np.r_[pts[:, 1], neg[:, 1]]); tab.insert(0, "lat", np.r_[pts[:, 0], neg[:, 0]])
tab["landslide"] = np.r_[np.ones(len(pts)), np.zeros(len(neg))].astype(int)
tab["year"] = np.r_[inv.year.values, np.full(len(neg), np.nan)]
tab["road_linked"] = np.r_[inv.road.astype(int).values, np.full(len(neg), np.nan)]
for c in ["slope", "relief", "tpi", "curv", "asp_sin", "asp_cos"]:
    tab[c] = tab[c].round(4)
tab.to_csv(os.path.join(OUT, "training_terrain.csv"), index=False)
print("training rows", len(tab), "landslides", int(tab.landslide.sum()))

# ---------- spatial cross-validated capture analysis (out-of-fold, so it is honest)
def rf():
    return RandomForestClassifier(n_estimators=300, min_samples_leaf=3, class_weight="balanced_subsample", random_state=0, n_jobs=-1)
X = tab[FEATS].values; y = tab.landslide.values
blk = lambda la, lo: np.floor(la / 0.1).astype(int) * 1000 + np.floor(lo / 0.1).astype(int)
gt = blk(tab.lat.values, tab.lon.values); gcell = blk(LA[mask], LO[mask])
cellX = np.c_[[G[k][mask] for k in FEATS]].T.astype("float32")
ub = np.unique(np.r_[gt, gcell]); perm = np.random.default_rng(0).permutation(ub); fold_of = {b: i % 5 for i, b in enumerate(perm)}
ft = np.array([fold_of[b] for b in gt]); fc = np.array([fold_of[b] for b in gcell])
oof_t = np.zeros(len(y)); oof_c = np.zeros(len(gcell))
for k in range(5):
    m = rf().fit(X[ft != k], y[ft != k])
    oof_t[ft == k] = m.predict_proba(X[ft == k])[:, 1]; oof_c[fc == k] = m.predict_proba(cellX[fc == k])[:, 1]
oof_auc = roc_auc_score(y, oof_t)
q50, q85 = np.quantile(oof_c, [0.5, 0.85]); pos = oof_t[y == 1]
cap_high, cap_med = float((pos >= q85).mean()), float((pos >= q50).mean())
print("out-of-fold AUC", round(oof_auc, 3), "| High zone (top 15% of area) holds", round(cap_high, 3), "| Medium+High (top 50%) holds", round(cap_med, 3))

# ---------- rainfall percentiles from the real IMD-based series
R = pd.read_csv(os.path.join(RAW, "wayanad_daily_rain.csv"), index_col=0, parse_dates=True).iloc[:, 0]
R = R.reindex(pd.date_range(R.index.min(), R.index.max()))
R.rename("mm").round(2).to_csv(os.path.join(OUT, "rain_daily.csv"), index_label="date")
cuts, win = {}, {}
for k in (1, 3, 7, 15):
    s = R.rolling(k, min_periods=k).sum(); j = s[(s.index.month >= 6) & (s.index.month <= 9)].dropna()
    cuts[k] = {p: round(float(np.quantile(j, p / 100)), 1) for p in (50, 75, 90, 95, 97, 99)}; win[k] = s
W = pd.DataFrame(win); W = W[(W.index.month >= 6) & (W.index.month <= 9)].dropna()
watch = (W >= pd.Series({k: cuts[k][90] for k in cuts})).any(axis=1)
warn = (W >= pd.Series({k: cuts[k][97] for k in cuts})).any(axis=1)
freq = dict(days=int(len(W)), watch_or_more=round(float(watch.mean()), 3), warning=round(float(warn.mean()), 3))
print("rain cut-offs (mm)", cuts); print("share of monsoon days:", freq)

# ---------- evidence file shown on the app's Evidence page
cv = pd.read_csv(os.path.join(RAW, "exp_cv_results.csv")); tr = pd.read_csv(os.path.join(RAW, "exp_temporal_results.csv"))
im = pd.read_csv(os.path.join(RAW, "exp_perm_importance_raw.csv"))
ev = dict(
    inventory=dict(n=int(len(pts)), road_linked=round(float(inv.road.mean()), 3),
                   material=inv.material.value_counts().to_dict(), movement=inv.movement.value_counts().to_dict(),
                   years={str(int(k)): int(v) for k, v in inv.year.dropna().value_counts().sort_index().items() if k >= 2010}),
    year_summary=pd.read_csv(os.path.join(RAW, "year_summary.csv")).to_dict("records"),
    cv_terrain=cv[cv.features == "terrain"].groupby(["model", "validation"])[["auc", "acc", "f1"]].mean().round(3).reset_index().to_dict("records"),
    cv_with_rain=cv[cv.features == "terrain+rain"].groupby(["model", "validation"]).auc.mean().round(3).reset_index().to_dict("records"),
    importance=im.groupby("feature").auc_drop.mean().round(3).sort_values(ascending=False).to_dict(),
    temporal=tr[tr.features == "terrain"].groupby("model")[["auc", "rec"]].mean().round(3).reset_index().to_dict("records"),
    capture=dict(oof_auc=round(oof_auc, 3), high_area_share=0.15, high_capture=round(cap_high, 3),
                 medhigh_area_share=0.5, medhigh_capture=round(cap_med, 3)),
    rain_cuts=cuts, alert_frequency=freq, study_cells=int(mask.sum()), n_pos=int(len(pts)), n_neg=int(len(neg)))
json.dump(ev, open(os.path.join(OUT, "evidence.json"), "w"), indent=1, default=float)
print("done")
