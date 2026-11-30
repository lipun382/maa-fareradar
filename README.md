# MAA FareRadar — Full-Stack Live Flight Tracker (FastAPI + GitHub Actions + PWA)

Automatically tracks the cheapest domestic India and international flights from **Chennai International Airport (MAA)** and serves them to a Google Play-ready Progressive Web App.

## Project Structure
- `frontend/` — PWA (`index.html`, `manifest.webmanifest`, `sw.js`, icons, `.well-known/assetlinks.json`). Fetches live fares from `./data/fares.json` by default, or from your deployed FastAPI `/api/fares` URL by setting `window.MAA_API_URL`.
- `backend/fetcher.py` — Fetches live INR fares from SerpApi Google Flights, updates `data/fares.json` & `frontend/data/fares.json`, and sends optional Telegram price-drop alerts.
- `backend/main.py` — FastAPI server (`GET /api/health`, `GET /api/fares`, `POST /api/alerts/check`, `POST /api/refresh`).
- `.github/workflows/update_fares.yml` — Scheduled GitHub Action that runs twice daily (6:30 AM & 6:30 PM IST) and commits refreshed fares automatically.
- `config/alert_thresholds.json` — Target INR thresholds for automated Telegram alerts.

## Quickstart 1: Zero-Cost Live Mode (GitHub Actions + Static Hosting)
1. Push this repository to GitHub.
2. Go to **Settings -> Secrets and variables -> Actions** and add:
   - `SERPAPI_KEY` (required — from https://serpapi.com/google-flights-api)
   - `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID` (optional — for price-drop alerts)
3. Deploy the `frontend/` folder to Cloudflare Pages, Vercel, Netlify, or GitHub Pages.
4. Every 12 hours, GitHub Actions refreshes `frontend/data/fares.json` and your hosted PWA automatically shows the latest fares.

## Quickstart 2: Run the FastAPI Backend Locally or in Docker
```bash
cp .env.example .env
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8000
```
Test the endpoints:
- `GET http://localhost:8000/api/health`
- `GET http://localhost:8000/api/fares?scope=international&max_price=20000`
- `POST http://localhost:8000/api/refresh` (with header `X-Admin-Token: <ADMIN_TOKEN>`)

Deploy `Dockerfile` to Render, Railway, Fly.io, or Google Cloud Run, then point `window.MAA_API_URL = "https://your-api-url/api/fares"` in `frontend/index.html`.

## Quickstart 3: Package for Google Play Store
See `frontend/README.md` for Bubblewrap TWA commands (`bubblewrap init` + `bubblewrap build`) and Digital Asset Links setup.
