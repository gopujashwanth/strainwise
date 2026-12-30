"""Strainwise backend. Run:  python backend/app.py   then open http://localhost:5000"""
import io
from pathlib import Path

import pandas as pd
from flask import Flask, Response, jsonify, request, send_from_directory

import image_model
import model

ROOT = Path(__file__).resolve().parent.parent
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024  # zips of photos can be big


@app.after_request
def cors(resp):  # lets the page work from Live Server (port 5500) too
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


@app.errorhandler(ValueError)
def bad_request(e):
    return jsonify(error=str(e)), 400


@app.errorhandler(413)
def too_big(e):
    return jsonify(error="File is too large (limit 200 MB)."), 413


@app.errorhandler(Exception)
def server_error(e):
    code = getattr(e, "code", 500)
    return jsonify(error=getattr(e, "description", None) or "Something went wrong on the server."), code


# ---- static frontend ----
@app.get("/")
def index():
    return send_from_directory(ROOT, "index.html")


@app.get("/css/<path:p>")
def css(p):
    return send_from_directory(ROOT / "css", p)


@app.get("/js/<path:p>")
def js(p):
    return send_from_directory(ROOT / "js", p)


# ---- status / dataset ----
@app.get("/api/status")
def status():
    return jsonify(dataset=model.public_info(), image_model=image_model.info())


def _file():
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ValueError("No file received.")
    return f


@app.post("/api/dataset")
def upload_dataset():
    f = _file()
    mode = request.form.get("mode", "append")
    if not f.filename.lower().endswith(".csv"):
        raise ValueError("Please upload a .csv file.")
    try:
        raw = pd.read_csv(io.BytesIO(f.read()))
    except Exception:
        raise ValueError("Couldn't read that CSV. Check it's comma-separated with a header row.")
    return jsonify(model.add_dataset(raw, "replace" if mode == "replace" else "append"))


@app.post("/api/dataset/reset")
def reset():
    model.reset_to_sample()
    return jsonify(ok=True)


@app.get("/api/dataset/template")
def template():
    return Response(model.template_csv(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=strainwise_template.csv"})


# ---- prediction ----
def _num(body, key, lo, hi):
    try:
        v = float(body[key])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"'{key}' must be a number.")
    return min(max(v, lo), hi)


@app.post("/api/predict")
def predict():
    b = request.get_json(silent=True) or {}
    s, T, P, N = b.get("strain", ""), _num(b, "temperature", 0, 100), _num(b, "ph", 0, 14), _num(b, "nutrient", 0, 100)
    out = {"yield": round(model.predict(s, T, P, N), 2)}
    if b.get("curve"):
        out["curve"] = model.temp_curve(s, P, N)
    return jsonify(out)


@app.post("/api/optimize")
def optimize():
    b = request.get_json(silent=True) or {}
    model.check_strain(b.get("strain", ""))
    return jsonify(model.optimize(b["strain"]))


# ---- images ----
@app.post("/api/image/train")
def image_train():
    return jsonify(image_model.train_from_zip(_file().read()))


def _match_strain(label):
    key = "".join(c for c in label.lower() if c.isalnum())
    for s in model.S.info["strains"]:
        if "".join(c for c in s.lower() if c.isalnum()) == key:
            return s
    return None


@app.post("/api/image/analyze")
def image_analyze():
    try:
        res = image_model.analyze(_file().read())
    except ValueError:
        raise
    except Exception:
        raise ValueError("Couldn't read that image. Try a JPG or PNG.")
    out = {"measurements": res["measurements"], "result": None, "note": None}
    if res["top"] is None:
        out["note"] = "No image model is trained yet, so the photo was measured but no strain was matched. Train one with labeled photos on the right."
        return jsonify(out)
    best = res["top"][0]
    strain = _match_strain(best["strain"])
    out["result"] = {"label": best["strain"], "confidence": best["prob"], "top": res["top"],
                     "strain": strain, "recommended": model.optimize(strain) if strain else None}
    if strain is None:
        out["note"] = f"'{best['strain']}' isn't in the yield dataset, so no conditions can be recommended. Add data for it in the Dataset section."
    return jsonify(out)


model.load_or_init()
image_model.load()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
