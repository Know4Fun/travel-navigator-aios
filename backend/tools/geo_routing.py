from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import httpx

from backend.config import Settings
from backend.schemas.domain import ProvenanceRecord, utc_now_iso
from backend.tools.curated_data import (
    CITY_CENTERS,
    CURATED_ATTRACTIONS,
    CURATED_DINING,
    CURATED_STAYS,
)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


async def search_poi_tool(arguments: Dict[str, Any], settings: Settings) -> Dict[str, Any]:
    """Tiered POI geocoder/search: AMap v3 -> OSM Nominatim -> Curated GeoDB."""
    city = str(arguments.get("city", "北京")).strip()
    keyword = str(arguments.get("keyword", "")).strip()
    category = str(arguments.get("category", "attractions")).strip()
    allow_live = bool(arguments.get("allow_live", settings.llm_provider != "mock"))

    # Tier 1: AMap POI search
    if allow_live and settings.amap_api_key and keyword:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    "https://restapi.amap.com/v3/place/text",
                    params={
                        "key": settings.amap_api_key,
                        "keywords": keyword,
                        "city": city,
                        "offset": 5,
                        "extensions": "all",
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            pois = []
            for p in (data.get("pois") or [])[:5]:
                loc = str(p.get("location", "")).split(",")
                if len(loc) == 2:
                    pois.append(
                        {
                            "name": p.get("name", keyword),
                            "lat": float(loc[1]),
                            "lng": float(loc[0]),
                            "address": p.get("address") or city,
                        }
                    )
            if pois:
                return {
                    "city": city,
                    "pois": pois,
                    "provider": "amap",
                    "provenance": ProvenanceRecord(
                        provider="amap",
                        source_title=f"高德地图 POI 检索 ({city}·{keyword})",
                        source_url="https://lbs.amap.com/",
                        fetched_at=utc_now_iso(),
                        confidence=0.96,
                    ).model_dump(),
                }
        except Exception:
            pass

    # Tier 2: Free OSM Nominatim geocoding for targeted POI or city
    if allow_live and keyword:
        try:
            async with httpx.AsyncClient(
                timeout=6.0,
                headers={"User-Agent": "TravelNavigatorAIOS/1.0 (https://github.com/Know4Fun)"},
            ) as client:
                resp = await client.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": f"{city} {keyword}", "format": "json", "limit": 3},
                )
                resp.raise_for_status()
                rows = resp.json()
            if isinstance(rows, list) and rows:
                pois = [
                    {
                        "name": keyword,
                        "lat": float(r["lat"]),
                        "lng": float(r["lon"]),
                        "address": str(r.get("display_name", city))[:120],
                    }
                    for r in rows[:3]
                ]
                return {
                    "city": city,
                    "pois": pois,
                    "provider": "osm_nominatim",
                    "provenance": ProvenanceRecord(
                        provider="osm_nominatim",
                        source_title=f"OpenStreetMap Nominatim ({city}·{keyword})",
                        source_url="https://nominatim.openstreetmap.org/",
                        fetched_at=utc_now_iso(),
                        confidence=0.88,
                    ).model_dump(),
                }
        except Exception:
            pass

    # Tier 3: Curated city GeoDB
    catalog = {
        "attractions": CURATED_ATTRACTIONS,
        "dining": CURATED_DINING,
        "stays": CURATED_STAYS,
    }.get(category, CURATED_ATTRACTIONS)

    city_items = catalog.get(city, [])
    if keyword:
        matched = [item for item in city_items if keyword in item["name"] or item["name"] in keyword]
        if matched:
            city_items = matched

    if city_items:
        pois = [
            {
                "name": item["name"],
                "lat": item["lat"],
                "lng": item["lng"],
                "address": f"{city} · {item['name']}",
                "cost_cny": item.get("cost_cny", 0),
                "duration_hours": item.get("duration_hours", 2.0),
                "open_window": item.get("open_window", "09:00-18:00"),
                "tags": item.get("tags", []),
                "description": item.get("description", ""),
                "tier": item.get("tier", "comfort"),
                "signature_items": item.get("signature_items", []),
            }
            for item in city_items
        ]
    else:
        base_lat, base_lng = CITY_CENTERS.get(city, (31.2304, 121.4737))
        pois = [
            {
                "name": keyword or f"{city}中心地标",
                "lat": base_lat,
                "lng": base_lng,
                "address": city,
            }
        ]

    return {
        "city": city,
        "pois": pois,
        "provider": "curated_fallback",
        "provenance": ProvenanceRecord(
            provider="curated_fallback",
            source_title=f"精选城市地理库 ({city})",
            fetched_at=utc_now_iso(),
            confidence=0.82,
        ).model_dump(),
    }


async def plan_route_tool(arguments: Dict[str, Any], settings: Settings) -> Dict[str, Any]:
    """Tiered route distance & duration estimation: AMap -> OSRM -> Haversine estimate."""
    origin_coord: Tuple[float, float] = (
        float(arguments.get("origin_lat", 39.9042)),
        float(arguments.get("origin_lng", 116.4074)),
    )
    dest_coord: Tuple[float, float] = (
        float(arguments.get("dest_lat", 39.9163)),
        float(arguments.get("dest_lng", 116.3972)),
    )
    allow_live = bool(arguments.get("allow_live", settings.llm_provider != "mock"))

    if allow_live and settings.amap_api_key:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    "https://restapi.amap.com/v3/direction/driving",
                    params={
                        "key": settings.amap_api_key,
                        "origin": f"{origin_coord[1]},{origin_coord[0]}",
                        "destination": f"{dest_coord[1]},{dest_coord[0]}",
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            paths = ((data.get("route") or {}).get("paths")) or []
            if paths:
                dist_km = round(float(paths[0]["distance"]) / 1000.0, 2)
                dur_min = max(5, round(float(paths[0]["duration"]) / 60.0))
                return {
                    "distance_km": dist_km,
                    "duration_minutes": dur_min,
                    "provider": "amap",
                    "provenance": ProvenanceRecord(
                        provider="amap",
                        source_title="高德地图路径规划",
                        source_url="https://lbs.amap.com/",
                        fetched_at=utc_now_iso(),
                        confidence=0.96,
                    ).model_dump(),
                }
        except Exception:
            pass

    if allow_live:
        try:
            url = (
                f"https://router.project-osrm.org/route/v1/driving/"
                f"{origin_coord[1]},{origin_coord[0]};{dest_coord[1]},{dest_coord[0]}"
            )
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(url, params={"overview": "false"})
                resp.raise_for_status()
                data = resp.json()
            routes = data.get("routes") or []
            if routes:
                dist_km = round(float(routes[0]["distance"]) / 1000.0, 2)
                dur_min = max(5, round(float(routes[0]["duration"]) / 60.0))
                return {
                    "distance_km": dist_km,
                    "duration_minutes": dur_min,
                    "provider": "osrm",
                    "provenance": ProvenanceRecord(
                        provider="osrm",
                        source_title="OSRM 开放路线规划引擎",
                        source_url="https://project-osrm.org/",
                        fetched_at=utc_now_iso(),
                        confidence=0.90,
                    ).model_dump(),
                }
        except Exception:
            pass

    km = haversine_km(origin_coord[0], origin_coord[1], dest_coord[0], dest_coord[1])
    est_min = max(8, round((km * 1.35 / 28.0) * 60))
    return {
        "distance_km": round(km * 1.35, 2),
        "duration_minutes": est_min,
        "provider": "curated_fallback",
        "provenance": ProvenanceRecord(
            provider="curated_fallback",
            source_title="空间距离推算",
            fetched_at=utc_now_iso(),
            confidence=0.80,
        ).model_dump(),
    }
