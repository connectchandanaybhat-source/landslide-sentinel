"""The 'where' part: terrain susceptibility.

Trains a random forest on REAL data (280 mapped Wayanad landslides and random non-landslide points,
described by SRTM terrain factors), scores every 120 m cell of the study area, and answers
questions about single locations. Everything is read from ../data, so the app runs offline.
"""
import os, zlib, struct
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
from sklearn.ensemble import RandomForestClassifier
from .places import bearing_name

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
FEATS = ["dem", "slope", "relief", "tpi", "curv", "asp_sin", "asp_cos"]
# factor name -> (columns in FEATS, unit, plain-language description)
FACTORS = {
    "Elevation": ([0], "m", "height above sea level"),
    "Slope steepness": ([1], "°", "how steep the ground is"),
    "Local relief": ([2], "m", "height change within about 200 m"),
    "Position on the slope": ([3], "m", "positive = higher than its surroundings, negative = lower"),
    "Curvature": ([4], "", "positive = bulging ridge, negative = hollow"),
    "Slope direction": ([5, 6], "", "the compass direction the slope faces"),
}
SUS_NAMES = {1: "Low", 2: "Medium", 3: "High"}
RAIN_NAMES = ["Normal", "Watch", "Warning"]
# rows: susceptibility Low/Medium/High; columns: rain Normal/Watch/Warning
RISK_MATRIX = [["Low", "Low", "Moderate"],
               ["Low", "Moderate", "High"],
               ["Moderate", "High", "Critical"]]
RISK_COLORS = {"Low": (90, 147, 103, 46), "Moderate": (227, 179, 65, 125),
               "High": (224, 122, 45, 170), "Critical": (163, 22, 47, 205)}


def risk_level(sus_class, rain_state):
    """sus_class 1..3, rain_state 0..2 -> Low / Moderate / High / Critical."""
    return RISK_MATRIX[sus_class - 1][rain_state]


def _png(rgba):
    """Tiny PNG writer (no image library needed)."""
    h, w, _ = rgba.shape
    raw = b"".join(b"\x00" + rgba[r].tobytes() for r in range(h))
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


class Geo:
    def __init__(self):
        g = np.load(os.path.join(DATA, "terrain_grid.npz"))
        self.lat, self.lon, self.mask = g["lat"].astype(float), g["lon"].astype(float), g["mask"]
        self.layers = {k: g[k].astype("float32") for k in FEATS}
        self.dlat = float(self.lat[0] - self.lat[1]); self.dlon = float(self.lon[1] - self.lon[0])
        tab = pd.read_csv(os.path.join(DATA, "training_terrain.csv"))
        self.table = tab
        X, y = tab[FEATS].values, tab.landslide.values
        # 300 trees; trained on 280 landslides + 1,400 random points (hence class_weight). The Section VII experiment
        # used 400 trees on balanced 280 + 280 samples; the AUC is identical (0.743) for 300 and 400 trees.
        self.model = RandomForestClassifier(n_estimators=300, min_samples_leaf=3, class_weight="balanced_subsample",
                                            random_state=0, n_jobs=-1).fit(X, y)
        self.background = np.median(X[y == 0], axis=0)  # a "typical" non-landslide spot
        # the "typical" value shown to users is the same typical non-landslide spot that the explanation swaps in
        self.typical = {n: float(self.background[cols[0]]) for n, (cols, _, _) in FACTORS.items()}
        # score every cell in the study area
        cells = np.stack([self.layers[k][self.mask] for k in FEATS], axis=1)
        sc = np.concatenate([self.model.predict_proba(cells[i:i + 40000])[:, 1] for i in range(0, len(cells), 40000)])
        self.scores = np.zeros(self.mask.shape, dtype="float32"); self.scores[self.mask] = sc
        self.sorted_scores = np.sort(sc)
        self.cut_med, self.cut_high = np.quantile(sc, [0.50, 0.85])
        self.cls = np.zeros(self.mask.shape, dtype="int8")
        self.cls[self.mask] = np.where(sc >= self.cut_high, 3, np.where(sc >= self.cut_med, 2, 1))
        pos = tab[tab.landslide == 1]
        self.pos = pos[["lat", "lon", "year"]].reset_index(drop=True)
        # type and road of each mapped landslide, matched by coordinates (shown in the clicked-spot report)
        inv = pd.read_csv(os.path.join(DATA, "..", "raw", "wayanad_inventory_clean.csv")).drop_duplicates(["lat", "lon"])
        inv["k"] = inv.lat.round(6).astype(str) + "," + inv.lon.round(6).astype(str)
        det = inv.set_index("k")[["material", "movement", "road"]]
        keys = self.pos.lat.round(6).astype(str) + "," + self.pos.lon.round(6).astype(str)
        self.pos["material"] = [det.material.get(k) for k in keys]; self.pos["movement"] = [det.movement.get(k) for k in keys]
        self.pos["road"] = [bool(det.road.get(k)) for k in keys]
        self.tree = cKDTree(self._xy(self.pos.lat.values, self.pos.lon.values))
        self._png = {}
        n = self.mask.sum()
        self.share = {c: round(float((self.cls[self.mask] == c).sum() / n), 3) for c in (1, 2, 3)}

    @staticmethod
    def _xy(lat, lon):
        return np.c_[np.asarray(lat) * 111000.0, np.asarray(lon) * 111000.0 * np.cos(np.radians(11.7))]

    # ---- bounds and cell lookup
    def bounds(self):
        return [[float(self.lat[-1] - self.dlat / 2), float(self.lon[0] - self.dlon / 2)],
                [float(self.lat[0] + self.dlat / 2), float(self.lon[-1] + self.dlon / 2)]]

    def cell(self, lat, lon):
        i = int(round((self.lat[0] - lat) / self.dlat)); j = int(round((lon - self.lon[0]) / self.dlon))
        if i < 0 or j < 0 or i >= self.mask.shape[0] or j >= self.mask.shape[1] or not self.mask[i, j]:
            return None
        return i, j

    def vector(self, i, j):
        return np.array([self.layers[k][i, j] for k in FEATS], dtype=float)

    # ---- one location
    def explain(self, x):
        """What-if explanation: how much does each factor move the score compared with a typical spot?"""
        base = self.model.predict_proba([x])[0, 1]; out = []
        for name, (cols, unit, desc) in FACTORS.items():
            y = x.copy(); y[cols] = self.background[cols]
            delta = base - self.model.predict_proba([y])[0, 1]
            val = None if name == "Slope direction" else float(x[cols[0]])
            out.append(dict(factor=name, value=val, unit=unit, typical=self.typical.get(name) if val is not None else None,
                            effect=round(float(delta), 3), meaning=desc))
        out.sort(key=lambda d: -abs(d["effect"]))
        return out

    def nearby(self, lat, lon):
        pt = self._xy([lat], [lon])
        d, _ = self.tree.query(pt, k=1)
        near1 = self.tree.query_ball_point(pt[0], 1000); near3 = self.tree.query_ball_point(pt[0], 3000)
        years = self.pos.loc[near3, "year"].dropna().astype(int).value_counts().sort_index()
        # the five closest mapped landslides, with distance, direction and what is known about each
        dd, ii = self.tree.query(pt, k=5); items = []
        for dist, i in zip(np.atleast_1d(dd[0]), np.atleast_1d(ii[0])):
            r = self.pos.iloc[int(i)]; yr = None if pd.isna(r.year) else int(r.year)
            kind = " ".join(str(x) for x in (r.material, r.movement) if isinstance(x, str) and x.lower() != "nan").strip().lower()
            items.append(dict(lat=float(r.lat), lon=float(r.lon), distance_m=int(round(float(dist))), direction=bearing_name(lat, lon, float(r.lat), float(r.lon)),
                              year=yr, kind=kind or None, near_road=bool(r.road)))
        return dict(nearest_m=int(round(float(d[0]))), within_1km=len(near1), within_3km=len(near3),
                    years_within_3km={str(k): int(v) for k, v in years.items()}, closest=items)

    def point(self, lat, lon):
        c = self.cell(lat, lon)
        if c is None:
            return None
        x = self.vector(*c); s = float(self.model.predict_proba([x])[0, 1]); k = int(self.cls[c])
        rank = float(np.searchsorted(self.sorted_scores, s) / len(self.sorted_scores))
        return dict(score=round(s, 3), sus_class=k, sus_name=SUS_NAMES[k], rank=round(rank * 100),
                    terrain={"elevation_m": round(float(x[0])), "slope_deg": round(float(x[1]), 1), "relief_m": round(float(x[2]), 1)},
                    factors=self.explain(x), history=self.nearby(lat, lon),
                    cell_center=[float(self.lat[c[0]]), float(self.lon[c[1]])])

    def quick(self, lat, lon):
        """Ground rating only (no explanation), cheap enough to run for every town. None outside the study area."""
        c = self.cell(lat, lon)
        return None if c is None else dict(sus_class=int(self.cls[c]), sus_name=SUS_NAMES[int(self.cls[c])], score=round(float(self.scores[c]), 3))

    # ---- map overlay
    def overlay(self, mode):
        """mode: 'sus' (terrain only) or a rain state name: Normal / Watch / Warning."""
        if mode in self._png:
            return self._png[mode]
        h, w = self.mask.shape; img = np.zeros((h, w, 4), dtype="uint8")
        for k in (1, 2, 3):
            if mode == "sus":
                col = RISK_COLORS[{1: "Low", 2: "Moderate", 3: "High"}[k]]
            else:
                col = RISK_COLORS[risk_level(k, RAIN_NAMES.index(mode))]
            img[self.cls == k] = col
        self._png[mode] = _png(img)
        return self._png[mode]
