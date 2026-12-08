# Web application: local development and deployment

The web app has two parts that sit beside the frozen assignment code and do not change it:

| Part | Folder | Hosting | What it is |
|---|---|---|---|
| API | `api/` | Render (free web service) | FastAPI wrapper that calls the real `apms` engine, verifier and benchmark code |
| Frontend | `frontend/` | Vercel | React + Vite + TypeScript + Tailwind + Recharts, reads only from the API |

All data is synthetic. The API computes a run in memory (about 10 s per strategy for 50 clients x 504 days); nothing is stored in a database.

## 1. Run locally

```bash
# terminal 1: API (repo root)
python -m venv .venv && source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install --no-deps -r requirements.lock && pip install -r api/requirements.txt
PYTHONPATH=src uvicorn api.main:app --port 8000               # Windows PowerShell: $env:PYTHONPATH="src"; uvicorn api.main:app --port 8000

# terminal 2: frontend
cd frontend && npm install && npm run dev                      # http://localhost:5173 (proxies /api to :8000)
```

Tests: `PYTHONPATH=src python -m pytest api/tests -q` (API), `cd frontend && npm test` (frontend), and the original `PYTHONPATH=src python -m pytest -q`.

## 2. Deploy the API on Render

1. Push this branch to GitHub (section 4).
2. Render dashboard -> **New + -> Blueprint** -> pick the repo/branch. Render reads `render.yaml`.
   If the project lives in a sub-folder of the repo (for example `yubi-challenge/`), add `rootDir: yubi-challenge` under the service in `render.yaml` first.
   (Manual alternative: New + -> Web Service; Runtime Python; Root Directory as above; Build `pip install --no-deps -r requirements.lock && pip install -r api/requirements.txt`; Start `PYTHONPATH=src uvicorn api.main:app --host 0.0.0.0 --port $PORT`; Health check path `/api/health`; env `PYTHON_VERSION=3.13.1`.)
3. Wait for the deploy, then open `https://<your-service>.onrender.com/api/health`. Expected: `{"status":"ok","engine":"apms","default_run":"running"}` and a few seconds later `"completed"`.
4. Keep the URL for the frontend. You will come back to set `APMS_CORS_ORIGINS` (step 3.4).

## 3. Deploy the frontend on Vercel

1. Vercel -> **Add New -> Project** -> import the repo.
2. **Root Directory:** `frontend` (or `yubi-challenge/frontend` if nested). Framework preset: Vite. Build `npm run build`, output `dist` (both are also in `frontend/vercel.json`, which also adds the single-page-app fallback so `/clients/C001` works on refresh).
3. **Environment variable:** `VITE_API_URL` = your Render URL, e.g. `https://apms-api.onrender.com` (no trailing slash). Vite embeds it at build time, so redeploy after changing it.
4. Deploy, then copy the Vercel URL and set it on Render: **Environment -> `APMS_CORS_ORIGINS`** = `https://<your-app>.vercel.app` (no trailing slash; comma-separate several). Optional `APMS_CORS_ORIGIN_REGEX` = `https://<your-app>-.*\.vercel\.app` for preview deployments. Render redeploys automatically.
5. Open the Vercel URL. The header should show **API online**.

## 4. Git commands (keep the frozen submission untouched)

```bash
git checkout -b web-app                 # never commit this to main: main holds the frozen submission
# copy api/, frontend/, render.yaml, docs/DEPLOYMENT.md into the repo root, then:
git add api frontend render.yaml docs/DEPLOYMENT.md
git status                              # confirm no node_modules, dist or .env are staged
git commit -m "Add web application: FastAPI service and React dashboard"
git push -u origin web-app
git rev-parse HEAD                      # commit SHA of the web-app work
```
Deploy Render and Vercel from the `web-app` branch. Do not push to `main` after the challenge cutoff.

## 5. Behaviour to expect on the free tiers

- Render's free service sleeps after about 15 minutes idle. The first request wakes it (typically 30-60 s) and then the sample run is recomputed (~10 s). During this the UI shows "Cannot reach the APMS API" or "The engine is simulating...", and recovers by itself because it keeps polling.
- Run results live in memory; a restart clears user-started runs. Only `APMS_MAX_STORED_RUNS` (3) are kept.
- The free instance has 512 MB RAM; a 3-strategy 50-client run peaked at about 123 MB in testing.

## 6. What was and was not verified

Verified in the build workspace: clean-venv install of exactly the Render build command (`pip check` clean); the Render start command with `$PORT`; the production frontend build pointed at an API on another origin with CORS (allowed origin accepted, other origins get no CORS header); deep links; all pages against the real API; API, frontend and original test suites.

**Not verified (needs your accounts):** the actual Render and Vercel builds, the deployed URLs, and cold-start timing on Render. Do not describe the site as live until you have opened both URLs.

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Header says **API offline** | Render asleep (wait and retry), wrong `VITE_API_URL`, or `APMS_CORS_ORIGINS` missing your exact Vercel origin |
| Browser console: CORS error | `APMS_CORS_ORIGINS` must match the origin exactly: scheme + host, no path, no trailing slash |
| Render build fails on pip | Ensure `PYTHON_VERSION=3.13.1` (or any 3.11+) and that the build command is the one above |
| Refreshing `/clients/C001` gives 404 on Vercel | `frontend/vercel.json` missing from the deployed root directory |
| "Run ... no longer exists" | Server restarted; pick the sample run again |
