from __future__ import annotations

from typing import Any, Dict

import httpx

from backend.config import Settings
from backend.schemas.domain import ProvenanceRecord, utc_now_iso
from backend.tools.curated_data import CITY_CENTERS

WMO_WEATHER_MAP = {
    0: "晴朗",
    1: "晴间多云",
    2: "多云",
    3: "阴天",
    45: "有雾",
    48: "冻雾",
    51: "毛毛雨",
    61: "小雨",
    63: "中雨",
    71: "小雪",
    80: "阵雨",
    95: "雷阵雨",
}


async def get_weather_tool(arguments: Dict[str, Any], settings: Settings) -> Dict[str, Any]:
    """Tiered weather tool: AMap (if key) -> Open-Meteo (zero-key live) -> seasonal fallback."""
    city = str(arguments.get("city", "北京")).strip()
    days = int(arguments.get("days", 3))
    allow_live = bool(arguments.get("allow_live", settings.llm_provider != "mock"))

    # Tier 1: AMap Weather if configured
    if allow_live and settings.amap_api_key:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    "https://restapi.amap.com/v3/weather/weatherInfo",
                    params={"key": settings.amap_api_key, "city": city, "extensions": "all"},
                )
                resp.raise_for_status()
                data = resp.json()
            forecasts = (data.get("forecasts") or [{}])[0].get("casts", [])
            if forecasts:
                lines = [
                    f"{c.get('date')}: {c.get('dayweather')} {c.get('nighttemp')}~{c.get('daytemp')}°C"
                    for c in forecasts[:days]
                ]
                return {
                    "city": city,
                    "summary": "；".join(lines),
                    "daily": forecasts[:days],
                    "provider": "amap",
                    "provenance": ProvenanceRecord(
                        provider="amap",
                        source_title=f"高德天气实况预报 ({city})",
                        source_url="https://lbs.amap.com/",
                        fetched_at=utc_now_iso(),
                        confidence=0.95,
                    ).model_dump(),
                }
        except Exception:
            pass

    # Tier 2: Zero-key live Open-Meteo forecast
    lat, lng = CITY_CENTERS.get(city, (39.9042, 116.4074))
    if allow_live:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                if city not in CITY_CENTERS:
                    geo = await client.get(
                        "https://geocoding-api.open-meteo.com/v1/search",
                        params={"name": city, "count": 1, "language": "zh"},
                    )
                    geo_data = geo.json()
                    if geo_data.get("results"):
                        lat = float(geo_data["results"][0]["latitude"])
                        lng = float(geo_data["results"][0]["longitude"])

                resp = await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": lat,
                        "longitude": lng,
                        "daily": "weather_code,temperature_2m_max,temperature_2m_min",
                        "timezone": "auto",
                        "forecast_days": min(max(days, 1), 7),
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            daily = data.get("daily") or {}
            dates = daily.get("time") or []
            codes = daily.get("weather_code") or []
            tmax = daily.get("temperature_2m_max") or []
            tmin = daily.get("temperature_2m_min") or []
            if dates:
                lines = []
                daily_items = []
                for idx, d in enumerate(dates[:days]):
                    cond = WMO_WEATHER_MAP.get(int(codes[idx]) if idx < len(codes) else 1, "多云")
                    lo = tmin[idx] if idx < len(tmin) else "--"
                    hi = tmax[idx] if idx < len(tmax) else "--"
                    lines.append(f"{d}: {cond} {lo}~{hi}°C")
                    daily_items.append({"date": d, "condition": cond, "min_c": lo, "max_c": hi})
                return {
                    "city": city,
                    "summary": "；".join(lines),
                    "daily": daily_items,
                    "provider": "open_meteo",
                    "provenance": ProvenanceRecord(
                        provider="open_meteo",
                        source_title=f"Open-Meteo 实时天气预报 ({city})",
                        source_url="https://open-meteo.com/",
                        fetched_at=utc_now_iso(),
                        confidence=0.94,
                    ).model_dump(),
                }
        except Exception:
            pass

    # Tier 3: Seasonal fallback
    fallback_summary = f"{city}近期多为晴到多云，建议按早晚温差准备外套并提前关注临近气象变化。"
    return {
        "city": city,
        "summary": fallback_summary,
        "daily": [],
        "provider": "curated_fallback",
        "provenance": ProvenanceRecord(
            provider="curated_fallback",
            source_title=f"{city}季节气候参考",
            fetched_at=utc_now_iso(),
            confidence=0.75,
        ).model_dump(),
    }
