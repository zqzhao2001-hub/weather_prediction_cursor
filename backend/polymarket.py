"""
Polymarket 天气市场共识数据管理
- 存储在 JSON 文件中, 支持 API 更新
- 从 Polymarket 网页提取的市场共识温度
"""

import json
import os
from datetime import date

DATA_FILE = os.path.join(os.path.dirname(__file__), "polymarket_data.json")


def _f_to_c(f_low, f_high=None):
    """华氏转摄氏, 返回区间中值"""
    if f_high is None:
        return round((f_low - 32) * 5 / 9, 1)
    return round(((f_low + f_high) / 2 - 32) * 5 / 9, 1)


def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    return {}


def save_data(data: dict):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def update_city_date(city_id: str, dt: str, consensus_temp: float, confidence: float = None, volume: str = None):
    data = load_data()
    key = f"{city_id}:{dt}"
    data[key] = {
        "city": city_id,
        "date": dt,
        "consensus_temp": consensus_temp,
        "confidence": confidence,
        "volume": volume,
    }
    save_data(data)
    return data[key]


def get_city_date(city_id: str, dt: str) -> dict | None:
    data = load_data()
    return data.get(f"{city_id}:{dt}")


def get_all_for_date(dt: str) -> dict:
    data = load_data()
    result = {}
    for key, val in data.items():
        if val["date"] == dt:
            result[val["city"]] = val
    return result


def get_all() -> list[dict]:
    return list(load_data().values())


def bulk_update(entries: list[dict]):
    data = load_data()
    for e in entries:
        key = f"{e['city']}:{e['date']}"
        data[key] = {
            "city": e["city"],
            "date": e["date"],
            "consensus_temp": e["consensus_temp"],
            "confidence": e.get("confidence"),
            "volume": e.get("volume"),
        }
    save_data(data)
    return len(entries)
