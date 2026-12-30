# Strainwise

Microbial strain selection and fermentation optimization: a web page plus a small Python backend that trains a yield model on your data.

```
strainwise/
├── index.html
├── css/style.css
├── js/app.js
└── backend/
    ├── app.py            # Flask API (also serves the page)
    ├── model.py          # yield model: cleaning, training, optimizer
    ├── image_model.py    # photo measurements + strain classifier
    ├── requirements.txt
    └── data/             # created on first run (saved dataset and models)
```

## Run it

```bash
pip install -r backend/requirements.txt
python backend/app.py
```

Open http://localhost:5000. The first start trains on a built-in synthetic sample dataset (about 20 seconds). If the backend isn't running, the page falls back to a demo curve and says so in the top bar.

The page also works from Live Server (port 5500); it talks to the backend on port 5000.

## Add a dataset at any time

Use the **Dataset** section. Upload a CSV with these columns (header spelling is flexible, e.g. `Temp (°C)`, `Yield (g/L)`):

| strain | temperature | ph | nutrient | yield |
|---|---|---|---|---|
| B. subtilis | 37.0 | 7.0 | 60 | 41.2 |

- **Add to current data** merges with what's loaded; **Replace** starts over. The model retrains immediately.
- New strain names appear in the dropdown automatically.
- Invalid rows (non-numeric values, pH outside 0–14, negative yield) are skipped and counted.
- At least 20 batches are needed to train. The Evaluation section shows a real R² and MAE on a held-out 20% once there are 40 or more.
- **Download template** gives you a correctly formatted file. **Reset** returns to the sample data.

## Get a result from a photo

Use the **Image** section. A photo is measured (dominant color, brightness, saturation, texture) and matched to a strain, then that strain's best temperature, pH and nutrient load come from the yield model.

The strain match needs an image model, which you train once with your own labeled photos: a `.zip` with one folder per strain, named exactly as in your dataset.

```
photos.zip
├── B. subtilis/   photo1.jpg photo2.jpg ...
└── E. coli/       photo1.jpg ...
```

At least 2 strains and 3 photos each (more is much better). Retrain any time by uploading another zip.

**Limits:** the image model uses color and texture features, so it works when strains look different and photos are taken under similar lighting and backgrounds. It won't reliably separate look-alike strains, and a strain name only gets conditions if it also exists in the yield dataset.

## Notes

- The built-in sample data is synthetic, for demonstration only. Upload your real batches and use **Replace**.
- The optimizer only searches the temperature/pH/nutrient ranges seen for that strain in the data, since the model can't be trusted outside them.
- Photos and datasets stay on your machine. Everything runs locally.
