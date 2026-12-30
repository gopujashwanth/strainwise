"""Yield model: dataset handling, training, prediction and optimization."""
import threading
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

DATA = Path(__file__).parent / "data"
DATA.mkdir(exist_ok=True)
DATASET_CSV = DATA / "dataset.csv"
MODEL_FILE = DATA / "model.joblib"

COLS = ["strain", "temperature", "ph", "nutrient", "yield"]
FEATURES = COLS[:4]
MIN_ROWS = 20          # smallest dataset we'll train on
MIN_HOLDOUT_ROWS = 40  # below this we skip the held-out test

# Header spellings we accept (compared after lowercasing and dropping punctuation).
ALIASES = {
    "strain": {"strain", "organism", "species", "microbe"},
    "temperature": {"temperature", "temp", "tempc", "temperaturec"},
    "ph": {"ph"},
    "nutrient": {"nutrient", "nutrients", "nutrientload", "nutrientconcentration",
                 "nutrientpct", "nutrientpercent"},
    "yield": {"yield", "yieldgl", "titre", "titer", "productyield"},
}

# Search space for the optimizer (matches the console sliders).
T_GRID = np.arange(20, 45.01, 0.5)
P_GRID = np.arange(3, 9.01, 0.25)
N_GRID = np.arange(0, 100.01, 5)
_GRID = np.array(np.meshgrid(T_GRID, P_GRID, N_GRID, indexing="ij")).reshape(3, -1).T

_lock = threading.Lock()


class State:
    df = None
    model = None
    info = {}


S = State()


# ---------------------------------------------------------------- dataset ---
def _norm(h):
    return "".join(c for c in str(h).lower() if c.isalnum())


def standardize(df):
    """Rename columns, coerce types, drop bad rows. Returns (clean_df, n_dropped)."""
    rename = {}
    for c in df.columns:
        n = _norm(c)
        for target, names in ALIASES.items():
            if n in names and target not in rename.values():
                rename[c] = target
    df = df.rename(columns=rename)
    missing = [c for c in COLS if c not in df.columns]
    if missing:
        raise ValueError(
            f"Missing column(s): {', '.join(missing)}. "
            "Expected: strain, temperature, ph, nutrient, yield.")
    df = df[COLS].copy()
    before = len(df)
    df["strain"] = df["strain"].astype("string").str.strip()
    for c in COLS[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna()
    df = df[df["strain"] != ""]
    df = df[(df["yield"] >= 0) & df["ph"].between(0, 14)]
    df["strain"] = df["strain"].astype(str)
    df = df.drop_duplicates().reset_index(drop=True)
    return df, before - len(df)


def make_sample(n_per=200, seed=7):
    """Synthetic demo data: one Gaussian response surface per strain, plus noise."""
    strains = {  # name: (T opt, pH opt, nutrient opt, max yield g/L)
        "B. subtilis": (37, 7.0, 60, 42),
        "E. coli": (37, 7.0, 55, 35),
        "S. cerevisiae": (30, 5.0, 65, 50),
        "P. pastoris": (28, 6.0, 70, 60),
        "C. glutamicum": (30, 7.2, 60, 48),
    }
    rng = np.random.default_rng(seed)
    frames = []
    for name, (t0, p0, n0, ymax) in strains.items():
        near = int(n_per * 0.6)
        T = np.r_[rng.normal(t0, 5, near), rng.uniform(20, 45, n_per - near)]
        P = np.r_[rng.normal(p0, 1.0, near), rng.uniform(3, 9, n_per - near)]
        N = np.r_[rng.normal(n0, 22, near), rng.uniform(0, 100, n_per - near)]
        T, P, N = np.clip(T, 20, 45), np.clip(P, 3, 9), np.clip(N, 0, 100)
        y = ymax * np.exp(-0.5 * (((T - t0) / 4) ** 2 + ((P - p0) / 0.9) ** 2 + ((N - n0) / 22) ** 2))
        y = np.clip(y + rng.normal(0, ymax * 0.03, n_per), 0, None)
        frames.append(pd.DataFrame({"strain": name, "temperature": T.round(1),
                                    "ph": P.round(2), "nutrient": N.round(0), "yield": y.round(2)}))
    return pd.concat(frames, ignore_index=True)


def template_csv():
    return make_sample(n_per=3, seed=1).to_csv(index=False)


# --------------------------------------------------------------- training ---
def _pipeline():
    pre = ColumnTransformer([("s", OneHotEncoder(handle_unknown="ignore"), ["strain"])],
                            remainder="passthrough")
    gb = GradientBoostingRegressor(n_estimators=400, max_depth=4, learning_rate=0.05,
                                   subsample=0.8, random_state=0)
    return Pipeline([("pre", pre), ("gb", gb)])


def train(df, source):
    if len(df) < MIN_ROWS:
        raise ValueError(f"Need at least {MIN_ROWS} valid batches to train; got {len(df)}.")
    X, y = df[FEATURES], df["yield"]
    metrics = None
    if len(df) >= MIN_HOLDOUT_ROWS:
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=0)
        p = _pipeline().fit(Xtr, ytr).predict(Xte)
        metrics = {"r2": round(float(r2_score(yte, p)), 3),
                   "mae": round(float(mean_absolute_error(yte, p)), 2),
                   "test_rows": int(len(yte))}
    model = _pipeline().fit(X, y)
    with _lock:
        S.df, S.model = df, model
        S.info = {"rows": int(len(df)), "source": source, "metrics": metrics,
                  "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                  "strains": sorted(df["strain"].unique().tolist())}
        S.info["strain_info"] = {s: optimize(s) for s in S.info["strains"]}
    df.to_csv(DATASET_CSV, index=False)
    joblib.dump({"model": S.model, "info": S.info}, MODEL_FILE)
    return metrics


def load_or_init():
    """On startup: restore the last saved model/data, or train on the sample."""
    if DATASET_CSV.exists() and MODEL_FILE.exists():
        try:
            saved = joblib.load(MODEL_FILE)
            S.df, S.model, S.info = pd.read_csv(DATASET_CSV), saved["model"], saved["info"]
            return
        except Exception:
            pass
    reset_to_sample()


def reset_to_sample():
    return train(make_sample(), "sample (synthetic)")


def add_dataset(raw_df, mode):
    new, dropped = standardize(raw_df)
    if new.empty:
        raise ValueError("No valid rows found in that file.")
    before = 0
    if mode == "append":
        before = len(S.df)
        combined = pd.concat([S.df, new], ignore_index=True).drop_duplicates().reset_index(drop=True)
        source = "sample + uploaded" if "sample" in S.info["source"] else "uploaded"
    else:
        combined, source = new, "uploaded"
    metrics = train(combined, source)
    return {"rows": int(len(combined)), "added": int(len(combined) - before),
            "dropped": int(dropped), "metrics": metrics}


# ------------------------------------------------------------- prediction ---
def _frame(strain, grid):
    return pd.DataFrame({"strain": strain, "temperature": grid[:, 0],
                         "ph": grid[:, 1], "nutrient": grid[:, 2]})


def check_strain(strain):
    if strain not in S.info["strains"]:
        raise ValueError(f"Unknown strain '{strain}'. Known: {', '.join(S.info['strains'])}.")


def predict(strain, T, P, N):
    check_strain(strain)
    row = pd.DataFrame([{"strain": strain, "temperature": T, "ph": P, "nutrient": N}])
    return max(0.0, float(S.model.predict(row)[0]))


def temp_curve(strain, P, N):
    check_strain(strain)
    grid = np.c_[T_GRID, np.full_like(T_GRID, P), np.full_like(T_GRID, N)]
    y = np.clip(S.model.predict(_frame(strain, grid)), 0, None)
    return [[float(t), round(float(v), 3)] for t, v in zip(T_GRID, y)]


def optimize(strain):
    """Grid-search the best conditions, limited to the range seen in this strain's data."""
    sub = S.df[S.df["strain"] == strain]
    lo = sub[["temperature", "ph", "nutrient"]].min().to_numpy()
    hi = sub[["temperature", "ph", "nutrient"]].max().to_numpy()
    mask = np.all((_GRID >= lo - 1e-9) & (_GRID <= hi + 1e-9), axis=1)
    grid = _GRID[mask] if mask.any() else _GRID
    pred = S.model.predict(_frame(strain, grid))
    i = int(np.argmax(pred))
    t, p, n = grid[i]
    return {"strain": strain, "temperature": float(t), "ph": float(p),
            "nutrient": float(n), "yield": round(max(0.0, float(pred[i])), 2)}


def public_info():
    info = dict(S.info)
    info["strains"] = [{"name": s, "optimum": {k: v[k] for k in ("temperature", "ph", "nutrient")},
                        "ceiling": v["yield"]} for s, v in S.info["strain_info"].items()]
    info.pop("strain_info", None)
    return info
