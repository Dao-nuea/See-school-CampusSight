"""Open-Meteo weather lookup used by the get_weather tool."""
from __future__ import annotations

import logging
from datetime import datetime

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WEATHER_CODES = {
    0: "晴",
    1: "大部晴朗",
    2: "多云",
    3: "阴",
    45: "雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "大毛毛雨",
    56: "冻毛毛雨",
    57: "强冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "强冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "小阵雨",
    81: "中阵雨",
    82: "强阵雨",
    85: "小阵雪",
    86: "强阵雪",
    95: "雷阵雨",
    96: "雷阵雨伴冰雹",
    99: "强雷阵雨伴冰雹",
}


def _weather_error(error: str, message: str) -> dict:
    return {"ok": False, "error": error, "message": message, "summary": message}


async def fetch_weather(
    settings: Settings,
    city: str | None = None,
    date: str | None = None,
) -> dict:
    """Return a compact weather result, never fabricated data."""
    city_name = (city or settings.weather_city or "").strip()
    if not city_name:
        return _weather_error("city_missing", "没有指定城市，也没有配置默认天气城市。")

    if date:
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return _weather_error("invalid_date", "日期格式应为 YYYY-MM-DD。")

    timeout = httpx.Timeout(settings.weather_timeout_seconds)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            geo_resp = await client.get(
                GEOCODING_URL,
                params={"name": city_name, "count": 1, "language": "zh", "format": "json"},
            )
            geo_resp.raise_for_status()
            geo = geo_resp.json()
            results = geo.get("results") or []
            if not results:
                return _weather_error("city_not_found", f"未找到城市“{city_name}”。")
            place = results[0]
            lat, lon = place["latitude"], place["longitude"]
            resolved_name = place.get("name") or city_name

            params = {
                "latitude": lat,
                "longitude": lon,
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "auto",
            }
            if date:
                params["start_date"] = date
                params["end_date"] = date
            else:
                params["forecast_days"] = 1

            resp = await client.get(FORECAST_URL, params=params)
            resp.raise_for_status()
            forecast = resp.json()
            daily = forecast.get("daily") or {}
            times = daily.get("time") or []
            if not times:
                return _weather_error("no_forecast", "天气服务没有返回可用预报。")

            code = (daily.get("weather_code") or [None])[0]
            description = WEATHER_CODES.get(code, "天气状况未知")
            tmin = (daily.get("temperature_2m_min") or [None])[0]
            tmax = (daily.get("temperature_2m_max") or [None])[0]
            pop = (daily.get("precipitation_probability_max") or [None])[0]
            pop_text = f"降水概率 {pop}%" if pop is not None else "降水概率未知"
            if pop is not None and pop >= 40:
                advice = "降水概率较高，建议带伞。"
            elif pop is not None:
                advice = "降水概率不高，可按需要带伞。"
            else:
                advice = "请结合实时天气和现场情况判断是否带伞。"
            summary = (
                f"{resolved_name} {times[0]}：{description}，"
                f"{tmin}~{tmax}℃，{pop_text}。{advice}"
            )
            return {
                "ok": True,
                "city": resolved_name,
                "date": times[0],
                "weather": description,
                "temperature_min_c": tmin,
                "temperature_max_c": tmax,
                "precipitation_probability_max_percent": pop,
                "advice": advice,
                "source": "Open-Meteo",
                "summary": summary,
            }
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.warning("Weather lookup failed for %s: %s", city_name, exc)
        return _weather_error("weather_unavailable", "天气服务暂时不可用，请稍后再试。")
