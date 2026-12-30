"""Image model: measures a culture photo and (once trained) matches it to a strain.

Features are colour histograms, mean/std per channel in RGB and HSV, and edge
density. That works for visually distinct cultures photographed under similar
conditions. For subtle strain differences, train on many photos per strain.
"""
import io
import zipfile
from pathlib import PurePosixPath

import joblib
import numpy as np
from PIL import Image
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import cross_val_score

from model import DATA

IMAGE_MODEL_FILE = DATA / "image_model.joblib"
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MAX_IMAGES = 2000
MAX_FILE_BYTES = 20 * 1024 * 1024
MIN_PER_CLASS = 3

_state = {"model": None, "info": {"trained": False}}


def _open(data):
    img = Image.open(io.BytesIO(data))
    img.load()
    return img.convert("RGB")


def features(img):
    img = img.resize((96, 96))
    rgb = np.asarray(img, dtype=np.float32) / 255
    hsv = np.asarray(img.convert("HSV"), dtype=np.float32) / 255
    f = []
    for arr in (rgb, hsv):
        for ch in range(3):
            hist, _ = np.histogram(arr[..., ch], bins=8, range=(0, 1))
            f += list(hist / hist.sum()) + [float(arr[..., ch].mean()), float(arr[..., ch].std())]
    gray = rgb.mean(axis=2)
    f += [float(np.abs(np.diff(gray, axis=1)).mean()), float(np.abs(np.diff(gray, axis=0)).mean())]
    return np.array(f, dtype=np.float32)


def measure(img):
    """Plain measurements of the photo itself (no model involved)."""
    small = img.resize((128, 128))
    rgb = np.asarray(small, dtype=np.float32)
    q = (rgb // 64).astype(int)
    key = q[..., 0] * 16 + q[..., 1] * 4 + q[..., 2]
    top = np.bincount(key.ravel()).argmax()
    dom = rgb[key == top].mean(axis=0).astype(int)
    hsv = np.asarray(small.convert("HSV"), dtype=np.float32) / 255
    gray = rgb.mean(axis=2) / 255
    edge = (np.abs(np.diff(gray, axis=1)).mean() + np.abs(np.diff(gray, axis=0)).mean()) / 2
    return {"dominant_color": "#%02x%02x%02x" % tuple(dom),
            "brightness": round(float(gray.mean()) * 100, 1),
            "saturation": round(float(hsv[..., 1].mean()) * 100, 1),
            "texture": round(float(edge) * 100, 1)}


def train_from_zip(data):
    """Zip layout: <strain name>/<photo>.jpg. Folder name = class label."""
    X, y = [], []
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("That file isn't a valid .zip.")
    for info in zf.infolist():
        p = PurePosixPath(info.filename)
        if (info.is_dir() or p.suffix.lower() not in IMG_EXT or len(p.parts) < 2
                or "__MACOSX" in p.parts or p.name.startswith(".")
                or info.file_size > MAX_FILE_BYTES):
            continue
        try:
            X.append(features(_open(zf.read(info))))
            y.append(p.parts[-2])
        except Exception:
            continue
        if len(X) >= MAX_IMAGES:
            break
    counts = {c: y.count(c) for c in sorted(set(y))}
    small = [c for c, n in counts.items() if n < MIN_PER_CLASS]
    if len(counts) < 2:
        raise ValueError("Need photos for at least 2 strains, each in its own folder.")
    if small:
        raise ValueError(f"Need at least {MIN_PER_CLASS} photos per strain. Too few for: {', '.join(small)}.")
    X = np.array(X)
    clf = RandomForestClassifier(n_estimators=300, random_state=0, class_weight="balanced")
    cv = min(5, min(counts.values()))
    acc = float(cross_val_score(clf, X, y, cv=cv).mean())
    clf.fit(X, y)
    _state["model"] = clf
    _state["info"] = {"trained": True, "classes": counts, "images": len(y),
                      "cv_accuracy": round(acc, 3)}
    joblib.dump(_state, IMAGE_MODEL_FILE)
    return _state["info"]


def load():
    if IMAGE_MODEL_FILE.exists():
        try:
            saved = joblib.load(IMAGE_MODEL_FILE)
            _state.update(saved)
        except Exception:
            pass


def info():
    return _state["info"]


def analyze(data):
    img = _open(data)
    out = {"measurements": measure(img), "top": None}
    clf = _state["model"]
    if clf is not None:
        proba = clf.predict_proba([features(img)])[0]
        order = np.argsort(proba)[::-1][:3]
        out["top"] = [{"strain": str(clf.classes_[i]), "prob": round(float(proba[i]), 3)} for i in order]
    return out
