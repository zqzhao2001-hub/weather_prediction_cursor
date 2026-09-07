"""
独立数据收集脚本
慢速爬取 Weather Underground 历史数据，避免被限流。
用法: python collect_data.py [--start 2024-01-01] [--end 2025-03-09]
"""

import requests
import time
import random
import sys
from datetime import datetime, timedelta, date

API_BASE = "https://api.weather.com/v1/location/RKSI:9:KR/observations/historical.json"
API_KEY = "e1f10a1e78da46f5b10a1e78da96f525"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.wunderground.com/",
    "Origin": "https://www.wunderground.com",
}


def fetch_chunk(start_date, end_date, max_retries=5):
    params = {
        "apiKey": API_KEY,
        "units": "m",
        "startDate": start_date.strftime("%Y%m%d"),
        "endDate": end_date.strftime("%Y%m%d"),
    }
    for attempt in range(max_retries):
        try:
            resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=30)
            if resp.status_code == 200:
                return resp.json().get("observations", [])
            elif resp.status_code == 403:
                wait = (attempt + 1) * 10 + random.uniform(2, 8)
                print(f"  ⚠ 限流 (403), 等待 {wait:.0f}s 后重试 ({attempt+1}/{max_retries})...")
                time.sleep(wait)
            else:
                print(f"  ✗ HTTP {resp.status_code}")
                return []
        except Exception as e:
            print(f"  ✗ 请求异常: {e}")
            time.sleep(5)
    return []


def aggregate_daily(observations):
    daily = {}
    for obs in observations:
        ts = obs.get("valid_time_gmt")
        if not ts:
            continue
        dt = datetime.utcfromtimestamp(ts)
        dt_local = dt + timedelta(hours=9)
        day_key = dt_local.date().isoformat()
        if day_key not in daily:
            daily[day_key] = {"temps": [], "humidities": [], "wind_speeds": [], "pressures": [], "dew_points": []}
        e = daily[day_key]
        if obs.get("temp") is not None: e["temps"].append(obs["temp"])
        if obs.get("rh") is not None: e["humidities"].append(obs["rh"])
        if obs.get("wspd") is not None: e["wind_speeds"].append(obs["wspd"])
        if obs.get("pressure") is not None: e["pressures"].append(obs["pressure"])
        if obs.get("dewPt") is not None: e["dew_points"].append(obs["dewPt"])

    result = {}
    for day_key, v in daily.items():
        if not v["temps"]:
            continue
        result[day_key] = {
            "date": day_key,
            "max_temp": max(v["temps"]),
            "min_temp": min(v["temps"]),
            "avg_temp": round(sum(v["temps"]) / len(v["temps"]), 1),
            "avg_humidity": round(sum(v["humidities"]) / len(v["humidities"]), 1) if v["humidities"] else None,
            "avg_wind_speed": round(sum(v["wind_speeds"]) / len(v["wind_speeds"]), 1) if v["wind_speeds"] else None,
            "avg_pressure": round(sum(v["pressures"]) / len(v["pressures"]), 1) if v["pressures"] else None,
            "avg_dew_point": round(sum(v["dew_points"]) / len(v["dew_points"]), 1) if v["dew_points"] else None,
            "observation_count": len(v["temps"]),
        }
    return result


def main():
    from database import SessionLocal, init_db
    from models import WeatherRecord

    init_db()

    start_str = "2024-01-01"
    end_str = "2025-03-09"
    for i, arg in enumerate(sys.argv[1:]):
        if arg == "--start" and i + 2 < len(sys.argv):
            start_str = sys.argv[i + 2]
        if arg == "--end" and i + 2 < len(sys.argv):
            end_str = sys.argv[i + 2]

    start = date.fromisoformat(start_str)
    end = date.fromisoformat(end_str)
    chunk_days = 3

    print(f"═══════════════════════════════════════════")
    print(f" Weather Underground 数据收集")
    print(f" 范围: {start} → {end}")
    print(f"═══════════════════════════════════════════")

    db = SessionLocal()
    total_saved = 0
    total_chunks = ((end - start).days // chunk_days) + 1
    chunk_idx = 0

    current = start
    while current <= end:
        chunk_end = min(current + timedelta(days=chunk_days - 1), end)
        chunk_idx += 1

        existing = db.query(WeatherRecord).filter(
            WeatherRecord.date >= current,
            WeatherRecord.date <= chunk_end,
        ).count()
        expected = (chunk_end - current).days + 1
        if existing >= expected:
            print(f"[{chunk_idx}/{total_chunks}] {current} ~ {chunk_end} ✓ 已有数据，跳过")
            current = chunk_end + timedelta(days=1)
            continue

        print(f"[{chunk_idx}/{total_chunks}] {current} ~ {chunk_end} 获取中...")
        observations = fetch_chunk(current, chunk_end)

        if observations:
            daily = aggregate_daily(observations)
            for day_key, vals in daily.items():
                d = date.fromisoformat(day_key)
                rec = db.query(WeatherRecord).filter(WeatherRecord.date == d).first()
                if rec:
                    rec.max_temp = vals["max_temp"]
                    rec.min_temp = vals["min_temp"]
                    rec.avg_temp = vals["avg_temp"]
                    rec.avg_humidity = vals["avg_humidity"]
                    rec.avg_wind_speed = vals["avg_wind_speed"]
                    rec.avg_pressure = vals["avg_pressure"]
                    rec.avg_dew_point = vals["avg_dew_point"]
                    rec.observation_count = vals["observation_count"]
                    rec.updated_at = datetime.utcnow()
                else:
                    db.add(WeatherRecord(
                        date=d,
                        max_temp=vals["max_temp"],
                        min_temp=vals["min_temp"],
                        avg_temp=vals["avg_temp"],
                        avg_humidity=vals["avg_humidity"],
                        avg_wind_speed=vals["avg_wind_speed"],
                        avg_pressure=vals["avg_pressure"],
                        avg_dew_point=vals["avg_dew_point"],
                        observation_count=vals["observation_count"],
                    ))
                total_saved += 1
            db.commit()
            days_got = len(daily)
            print(f"  ✓ 保存 {days_got} 天 | 累计 {total_saved} 天")
        else:
            print(f"  ✗ 无数据")

        current = chunk_end + timedelta(days=1)
        delay = random.uniform(6, 12)
        print(f"  ⏳ 等待 {delay:.0f}s...")
        time.sleep(delay)

    db.close()
    print(f"\n═══════════════════════════════════════════")
    print(f" 完成！共收集 {total_saved} 天数据")
    print(f"═══════════════════════════════════════════")


if __name__ == "__main__":
    main()
