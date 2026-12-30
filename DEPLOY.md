# Deploying Strainwise (Vercel frontend + Render backend)

1. Push this folder to a GitHub repository.
2. Render: New > Web Service > pick the repo.
   Build command:  pip install -r backend/requirements.txt
   Start command:  gunicorn --chdir backend --bind 0.0.0.0:$PORT --workers 1 --timeout 120 app:app
   Copy the URL it gives you (https://something.onrender.com).
3. Put that URL in js/config.js (window.STRAINWISE_API = "https://something.onrender.com";), commit and push.
4. Vercel: Add New > Project > import the same repo > Deploy (vercel.json already sets the build).
5. Open the Vercel URL; the top badge should say "Model online".
