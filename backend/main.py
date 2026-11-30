"""FastAPI backend for MAA FareRadar."""
from __future__ import annotations

import os
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.fetcher import load_existing_payload, refresh_all_fares

app = FastAPI(
    title="MAA FareRadar API",
    version="1.0.0",
    description="Live cheapest domestic India and international flight fares from Chennai International Airport (MAA).",
)

allowed_origins = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class WatchItem(BaseModel):
    iata: str = Field(..., min_length=3, max_length=3)
    city: str
    targetFare: int = Field(..., ge=500)


class AlertCheckRequest(BaseModel):
    watchlist: list[WatchItem]


@app.get("/api/health")
def health() -> dict:
    payload = load_existing_payload()
    return {
        "status": "ok",
        "origin": payload.get("origin", "MAA"),
        "updated_at": payload.get("updated_at"),
        "source": payload.get("source"),
        "route_count": len(payload.get("routes", [])),
    }


@app.get("/api/fares")
def get_fares(
    scope: Literal["all", "domestic", "international"] = "all",
    region: str | None = Query(default=None),
    max_price: int | None = Query(default=None, ge=500),
    direct_only: bool = False,
) -> dict:
    payload = load_existing_payload()
    routes = payload.get("routes", [])
    filtered = []
    for r in routes:
        if scope != "all" and r.get("scope") != scope:
            continue
        if region and region != "all" and r.get("region") != region:
            continue
        if direct_only and not r.get("direct"):
            continue
        fares = [f for f in (r.get("returnFare"), r.get("oneWayFare")) if isinstance(f, (int, float))]
        if max_price is not None and (not fares or min(fares) > max_price):
            continue
        filtered.append(r)

    return {
        "origin": payload.get("origin", "MAA"),
        "currency": payload.get("currency", "INR"),
        "updated_at": payload.get("updated_at"),
        "source": payload.get("source"),
        "count": len(filtered),
        "routes": filtered,
    }


@app.post("/api/alerts/check")
def check_alerts(body: AlertCheckRequest) -> dict:
    payload = load_existing_payload()
    by_iata = {r["iata"].upper(): r for r in payload.get("routes", [])}
    hits = []
    for item in body.watchlist:
        route = by_iata.get(item.iata.upper())
        if not route:
            continue
        fares = [f for f in (route.get("returnFare"), route.get("oneWayFare")) if isinstance(f, (int, float))]
        if not fares:
            continue
        lowest = min(fares)
        if lowest <= item.targetFare:
            hits.append({
                "iata": route["iata"],
                "city": route["city"],
                "liveFare": lowest,
                "targetFare": item.targetFare,
                "savings": item.targetFare - lowest,
            })
    return {"updated_at": payload.get("updated_at"), "hits": hits}


@app.post("/api/refresh")
def trigger_refresh(
    x_admin_token: str | None = Header(default=None),
    days_ahead: int = Query(default=30, ge=1, le=330),
    trip_days: int = Query(default=5, ge=1, le=60),
) -> dict:
    expected = os.getenv("ADMIN_TOKEN", "").strip()
    if not expected or x_admin_token != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Admin-Token header.")
    try:
        updated = refresh_all_fares(days_ahead=days_ahead, trip_days=trip_days)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {
        "status": "refreshed",
        "updated_at": updated.get("updated_at"),
        "routes_refreshed": updated.get("routes_refreshed", 0),
    }
