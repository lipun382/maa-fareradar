"""Free Chennai (MAA) flight fare fetcher powered by Travelpayouts Aviasales Data API v3."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "fares.json"
FRONTEND_DATA_FILE = ROOT_DIR / "frontend" / "data" / "fares.json"
ALERTS_CONFIG = ROOT_DIR / "config" / "alert_thresholds.json"

AVIASALES_V3_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
ORIGIN_IATA = "MAA"

AIRLINE_NAMES = {
    "6E": "IndiGo",
    "AI": "Air India",
    "IX": "Air India Express",
    "QP": "Akasa Air",
    "SG": "SpiceJet",
    "9I": "Alliance Air",
    "AK": "AirAsia",
    "FD": "Thai AirAsia",
    "QZ": "Indonesia AirAsia",
    "TG": "Thai Airways",
    "SL": "Thai Lion Air",
    "SQ": "Singapore Airlines",
    "TR": "Scoot",
    "MH": "Malaysia Airlines",
    "OD": "Batik Air",
    "ID": "Batik Air Indonesia",
    "GA": "Garuda Indonesia",
    "UL": "SriLankan Airlines",
}


def load_existing_payload() -> dict[str, Any]:
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return {"origin": ORIGIN_IATA, "currency": "INR", "updated_at": None, "source": "travelpayouts_aviasales_v3", "routes": []}


def format_duration(minutes: int | None) -> str | None:
    if not minutes or minutes <= 0:
        return None
    h, m = divmod(int(minutes), 60)
    return f"{h}h {m:02d}m"


def short_date(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%-d %b")
    except Exception:
        return iso_str[:10]


def query_aviasales(
    client: httpx.Client,
    token: str,
    dest_iata: str,
    one_way: bool,
    market: str = "in",
) -> dict[str, Any] | None:
    params = {
        "origin": ORIGIN_IATA,
        "destination": dest_iata,
        "currency": "inr",
        "market": market,
        "one_way": "true" if one_way else "false",
        "sorting": "price",
        "limit": 5,
        "token": token,
    }
    headers = {"X-Access-Token": token}
    resp = client.get(AVIASALES_V3_URL, params=params, headers=headers, timeout=20.0)
    resp.raise_for_status()
    body = resp.json()
    if not body.get("success"):
        return None
    items = body.get("data") or []
    if not items:
        return None
    return min(
        (x for x in items if isinstance(x.get("price"), (int, float))),
        key=lambda x: x["price"],
        default=None,
    )


def fetch_route_fares(client: httpx.Client, token: str, dest_iata: str, market: str = "in") -> dict[str, Any] | None:
    rt = query_aviasales(client, token, dest_iata, one_way=False, market=market)
    ow = query_aviasales(client, token, dest_iata, one_way=True, market=market)
    if not rt and not ow:
        return None

    primary = rt or ow
    airline_code = str(primary.get("airline") or "").upper()
    airline_name = AIRLINE_NAMES.get(airline_code, airline_code or "Multiple")
    transfers = primary.get("transfers")
    is_direct = (transfers == 0) if isinstance(transfers, int) else False

    dep = short_date(primary.get("departure_at"))
    ret = short_date(primary.get("return_at"))
    window = f"{dep} – {ret} (RT)" if (rt and dep and ret) else (f"{dep} (1W)" if dep else "Upcoming deal")

    link_path = primary.get("link") or ""
    source_url = (
        f"https://www.aviasales.com{link_path}"
        if link_path.startswith("/")
        else f"https://www.google.com/travel/flights?q=Flights+from+MAA+to+{dest_iata}"
    )

    update: dict[str, Any] = {
        "direct": is_direct,
        "airline": airline_name,
        "window": window,
        "sourceName": "Aviasales / Travelpayouts",
        "sourceUrl": source_url,
    }
    if rt and isinstance(rt.get("price"), (int, float)):
        update["returnFare"] = int(round(rt["price"]))
    if ow and isinstance(ow.get("price"), (int, float)):
        update["oneWayFare"] = int(round(ow["price"]))
    dur = format_duration(primary.get("duration") or primary.get("duration_to"))
    if dur:
        update["duration"] = dur
    return update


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
    token = os.getenv("TRAVELPAYOUTS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("TRAVELPAYOUTS_TOKEN environment variable is required.")

    market = os.getenv("AVIASALES_MARKET", "in").strip() or "in"
    payload = load_existing_payload()
    routes = payload.get("routes", [])
    subset = routes[:max_routes] if max_routes else routes

    updated_count = 0
    with httpx.Client() as client:
        for route in subset:
            try:
                live = fetch_route_fares(client, token, route["iata"], market=market)
                if live:
                    route.update(live)
                    updated_count += 1
                    print(f"[ok] MAA -> {route['iata']}: RT={route.get('returnFare')} 1W={route.get('oneWayFare')}")
                else:
                    print(f"[skip] MAA -> {route['iata']}: no cached fares returned")
            except Exception as exc:
                print(f"[warn] MAA -> {route['iata']} failed (keeping previous fare): {exc}", file=sys.stderr)
            time.sleep(0.25)

    payload["updated_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload["source"] = "travelpayouts_aviasales_v3"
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
    limit = int(os.getenv("MAX_ROUTES", "0")) or None
    result = refresh_all_fares(max_routes=limit)
    print(f"Done. Refreshed {result.get('routes_refreshed', 0)} routes at {result['updated_at']}.")
