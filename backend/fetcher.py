"""Live Chennai (MAA) flight fare fetcher powered by SerpApi Google Flights."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "fares.json"
FRONTEND_DATA_FILE = ROOT_DIR / "frontend" / "data" / "fares.json"
ALERTS_CONFIG = ROOT_DIR / "config" / "alert_thresholds.json"

SERPAPI_URL = "https://serpapi.com/search"
ORIGIN_IATA = "MAA"


def load_existing_payload() -> dict[str, Any]:
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return {"origin": ORIGIN_IATA, "currency": "INR", "updated_at": None, "source": "serpapi", "routes": []}


def format_duration(minutes: int | None) -> str | None:
    if not minutes or minutes <= 0:
        return None
    h, m = divmod(int(minutes), 60)
    return f"{h}h {m:02d}m"


def fetch_route_fare(
    client: httpx.Client,
    api_key: str,
    dest_iata: str,
    outbound: str,
    inbound: str,
) -> dict[str, Any] | None:
    params = {
        "engine": "google_flights",
        "departure_id": ORIGIN_IATA,
        "arrival_id": dest_iata,
        "outbound_date": outbound,
        "return_date": inbound,
        "currency": "INR",
        "hl": "en",
        "gl": "in",
        "type": "1",  # 1 = round trip
        "api_key": api_key,
    }
    resp = client.get(SERPAPI_URL, params=params, timeout=25.0)
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("best_flights") or data.get("other_flights") or []
    if not candidates:
        return None

    cheapest = min(
        (c for c in candidates if isinstance(c.get("price"), (int, float))),
        key=lambda c: c["price"],
        default=None,
    )
    if not cheapest:
        return None

    legs = cheapest.get("flights") or []
    airlines = sorted({leg.get("airline") for leg in legs if leg.get("airline")})
    return {
        "returnFare": int(cheapest["price"]),
        "direct": len(legs) == 1,
        "duration": format_duration(cheapest.get("total_duration")),
        "airline": " / ".join(airlines) if airlines else "Multiple",
        "window": f"{outbound} – {inbound}",
        "sourceName": "Google Flights (Live)",
        "sourceUrl": f"https://www.google.com/travel/flights?q=Flights+from+MAA+to+{dest_iata}+on+{outbound}+through+{inbound}",
    }


def send_telegram_alert(messages: list[str]) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id or not messages:
        return
    text = "MAA FareRadar Price Alerts:\n" + "\n".join(messages)
    try:
        httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=15.0,
        )
    except Exception as exc:
        print(f"[warn] Telegram alert failed: {exc}", file=sys.stderr)


def check_thresholds(routes: list[dict[str, Any]]) -> list[str]:
    if not ALERTS_CONFIG.exists():
        return []
    thresholds = json.loads(ALERTS_CONFIG.read_text(encoding="utf-8"))
    by_iata = {r["iata"]: r for r in routes}
    hits: list[str] = []
    for item in thresholds:
        route = by_iata.get(item["iata"])
        if not route:
            continue
        fares = [f for f in (route.get("returnFare"), route.get("oneWayFare")) if isinstance(f, (int, float))]
        if not fares:
            continue
        lowest = min(fares)
        if lowest <= item["target_inr"]:
            hits.append(f"- MAA -> {route['city']} ({route['iata']}): INR {lowest:,} (target INR {item['target_inr']:,})")
    return hits


def refresh_all_fares(days_ahead: int = 30, trip_days: int = 5, max_routes: int | None = None) -> dict[str, Any]:
    api_key = os.getenv("SERPAPI_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SERPAPI_KEY environment variable is required to fetch live fares.")

    payload = load_existing_payload()
    routes = payload.get("routes", [])
    outbound_dt = date.today() + timedelta(days=days_ahead)
    inbound_dt = outbound_dt + timedelta(days=trip_days)
    outbound_str = outbound_dt.isoformat()
    inbound_str = inbound_dt.isoformat()

    updated_count = 0
    subset = routes[:max_routes] if max_routes else routes

    with httpx.Client() as client:
        for route in subset:
            try:
                live = fetch_route_fare(client, api_key, route["iata"], outbound_str, inbound_str)
                if live:
                    route.update(live)
                    updated_count += 1
                    print(f"[ok] MAA -> {route['iata']}: INR {live['returnFare']}")
                else:
                    print(f"[skip] MAA -> {route['iata']}: no flights returned")
            except Exception as exc:
                print(f"[warn] MAA -> {route['iata']} failed (keeping previous fare): {exc}", file=sys.stderr)
            time.sleep(0.4)

    payload["updated_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload["source"] = "serpapi_google_flights"
    payload["routes_refreshed"] = updated_count

    serialized = json.dumps(payload, indent=2)
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    FRONTEND_DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(serialized, encoding="utf-8")
    FRONTEND_DATA_FILE.write_text(serialized, encoding="utf-8")

    hits = check_thresholds(routes)
    if hits:
        print("Threshold hits:\n" + "\n".join(hits))
        send_telegram_alert(hits)

    return payload


if __name__ == "__main__":
    days = int(os.getenv("LOOKAHEAD_DAYS", "30"))
    trip = int(os.getenv("TRIP_LENGTH_DAYS", "5"))
    limit = int(os.getenv("MAX_ROUTES", "0")) or None
    result = refresh_all_fares(days_ahead=days, trip_days=trip, max_routes=limit)
    print(f"Done. Refreshed {result.get('routes_refreshed', 0)} routes at {result['updated_at']}.")
