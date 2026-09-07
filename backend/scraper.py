"""
多城市天气数据收集模块
- 主数据源: Open-Meteo Archive API
- 验证数据源: Weather Underground
"""

import requests
import time
from datetime import datetime, timedelta, date
from sqlalchemy.orm import Session
from models import WeatherRecord
from cities import CITIES

OPEN_METEO_URL = "https://archive-api.open-meteo.com/v1/archive"

WU_API_BASE = "https://api.weather.com/v1/location/{station}/observations/historical.json"
WU_API_KEY = "e1f10a1e78da46f5b10a1e78da96f525"
WU_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Referer": "https://www.wunderground.com/",
}

DAILY_PARAMS = [
    "temperature_2m_max", "temperature_2m_min", "temperature_2m_mean",
    "relative_humidity_2m_mean", "wind_speed_10m_max",
    "precipitation_sum", "surface_pressure_mean",
    "shortwave_radiation_sum", "wind_direction_10m_dominant",
    "et0_fao_evapotranspiration",
]


def fetch_open_meteo(lat: float, lon: float, tz: str, start_date: date, end_date: date) -> dict | None:
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "daily": ",".join(DAILY_PARAMS),
        "timezone": tz,
    }
    try:
        resp = requests.get(OPEN_METEO_URL, params=params, timeout=30)
        resp.raise_for_status()
        return resp.json().get("daily")
    except requests.RequestException as e:
        print(f"[Scraper] Open-Meteo failed: {e}")
        return None


def fetch_wu_daily(station: str, target_date: date) -> dict | None:
    url = WU_API_BASE.format(station=station)
    params = {"apiKey": WU_API_KEY, "units": "m", "startDate": target_date.strftime("%Y%m%d"), "endDate": target_date.strftime("%Y%m%d")}
    try:
        resp = requests.get(url, params=params, headers=WU_HEADERS, timeout=30)
        if resp.status_code != 200:
            return None
        obs = resp.json().get("observations", [])
        temps = [o["temp"] for o in obs if o.get("temp") is not None]
        return {"max_temp": max(temps), "min_temp": min(temps)} if temps else None
    except Exception:
        return None


def save_open_meteo_to_db(db: Session, city_id: str, daily_data: dict) -> int:
    if not daily_data or "time" not in daily_data:
        return 0
    saved = 0
    for i, day_str in enumerate(daily_data["time"]):
        d = date.fromisoformat(day_str)
        max_t = daily_data.get("temperature_2m_max", [None])[i]
        min_t = daily_data.get("temperature_2m_min", [None])[i]
        if max_t is None or min_t is None:
            continue
        vals = {
            "max_temp": max_t,
            "min_temp": min_t,
            "avg_temp": daily_data.get("temperature_2m_mean", [None])[i] or round((max_t + min_t) / 2, 1),
            "avg_humidity": daily_data.get("relative_humidity_2m_mean", [None])[i],
            "avg_wind_speed": daily_data.get("wind_speed_10m_max", [None])[i],
            "avg_pressure": daily_data.get("surface_pressure_mean", [None])[i],
            "precipitation": daily_data.get("precipitation_sum", [None])[i],
            "shortwave_radiation": daily_data.get("shortwave_radiation_sum", [None])[i],
            "wind_direction": daily_data.get("wind_direction_10m_dominant", [None])[i],
            "evapotranspiration": daily_data.get("et0_fao_evapotranspiration", [None])[i],
        }
        existing = db.query(WeatherRecord).filter(WeatherRecord.city == city_id, WeatherRecord.date == d).first()
        if existing:
            for k, v in vals.items():
                setattr(existing, k, v)
            existing.updated_at = datetime.utcnow()
        else:
            db.add(WeatherRecord(city=city_id, date=d, **vals))
        saved += 1
    db.commit()
    return saved


def scrape_city(db: Session, city_id: str, start: date, end: date) -> int:
    cfg = CITIES[city_id]
    chunk_size = 90
    total = 0
    current = start
    while current <= end:
        chunk_end = min(current + timedelta(days=chunk_size - 1), end)
        existing = db.query(WeatherRecord).filter(
            WeatherRecord.city == city_id,
            WeatherRecord.date >= current,
            WeatherRecord.date <= chunk_end,
        ).count()
        if existing >= (chunk_end - current).days + 1:
            current = chunk_end + timedelta(days=1)
            continue
        print(f"[Scraper] {cfg['name']} {current}~{chunk_end}...")
        daily = fetch_open_meteo(cfg["lat"], cfg["lon"], cfg["tz"], current, chunk_end)
        if daily:
            total += save_open_meteo_to_db(db, city_id, daily)
        current = chunk_end + timedelta(days=1)
        time.sleep(0.3)
    return total


def scrape_all_cities(db: Session, start: date, end: date) -> dict:
    results = {}
    for city_id in CITIES:
        count = scrape_city(db, city_id, start, end)
        results[city_id] = count
        print(f"[Scraper] {CITIES[city_id]['name']}: {count} days")
    return results


def fetch_wu_observations(station: str, start_date: date, end_date: date) -> list[dict]:
    url = WU_API_BASE.format(station=station)
    params = {"apiKey": WU_API_KEY, "units": "m", "startDate": start_date.strftime("%Y%m%d"), "endDate": end_date.strftime("%Y%m%d")}
    try:
        resp = requests.get(url, params=params, headers=WU_HEADERS, timeout=30)
        if resp.status_code != 200:
            return []
        return resp.json().get("observations", [])
    except Exception:
        return []


def aggregate_wu_daily(observations: list[dict], tz_offset: int = 9) -> dict[str, dict]:
    daily = {}
    for obs in observations:
        ts = obs.get("valid_time_gmt")
        if not ts or obs.get("temp") is None:
            continue
        dt_local = datetime.utcfromtimestamp(ts) + timedelta(hours=tz_offset)
        day_key = dt_local.date().isoformat()
        if day_key not in daily:
            daily[day_key] = []
        daily[day_key].append(obs["temp"])
    return {k: {"max_temp": max(v), "count": len(v)} for k, v in daily.items() if v}
