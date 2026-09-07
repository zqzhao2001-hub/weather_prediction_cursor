"""
多城市配置 — 含地区分类和气候特征
地区分类影响特征工程和模型超参数
"""

# 地区分类:
#   continental  — 大陆性，昼夜/季节温差大，气压系统影响显著
#   maritime     — 海洋性温带，湿度稳定，风向影响大
#   tropical     — 热带/亚热带海洋，高湿低温差
#   subtropical  — 亚热带季风，梅雨/台风季影响明显
#   semi_arid    — 半干旱大陆，辐射/蒸发因子权重高

CITIES = {
    "seoul": {
        "name": "首尔", "name_en": "Seoul",
        "lat": 37.5665, "lon": 126.978,
        "tz": "Asia/Seoul", "tz_offset": 9,
        "wu_station": "RKSI:9:KR",
        "region": "continental",
        "climate_notes": "东亚季风, 冬冷夏热",
    },
    "nyc": {
        "name": "纽约", "name_en": "New York",
        "lat": 40.7128, "lon": -74.006,
        "tz": "America/New_York", "tz_offset": -5,
        "wu_station": "KLGA:9:US",
        "region": "continental",
        "climate_notes": "大西洋沿岸大陆性, 暴风雪/热浪",
    },
    "london": {
        "name": "伦敦", "name_en": "London",
        "lat": 51.5074, "lon": -0.1278,
        "tz": "Europe/London", "tz_offset": 0,
        "wu_station": "EGLL:9:GB",
        "region": "maritime",
        "climate_notes": "温带海洋性, 全年温和多雨",
    },
    "miami": {
        "name": "迈阿密", "name_en": "Miami",
        "lat": 25.7617, "lon": -80.1918,
        "tz": "America/New_York", "tz_offset": -5,
        "wu_station": "KMIA:9:US",
        "region": "tropical",
        "climate_notes": "热带季风, 飓风季, 高湿",
    },
    "seattle": {
        "name": "西雅图", "name_en": "Seattle",
        "lat": 47.6062, "lon": -122.3321,
        "tz": "America/Los_Angeles", "tz_offset": -8,
        "wu_station": "KSEA:9:US",
        "region": "maritime",
        "climate_notes": "太平洋海洋性, 多雨温和",
    },
    "ankara": {
        "name": "安卡拉", "name_en": "Ankara",
        "lat": 39.9334, "lon": 32.8597,
        "tz": "Europe/Istanbul", "tz_offset": 3,
        "wu_station": "LTAC:9:TR",
        "region": "semi_arid",
        "climate_notes": "半干旱大陆性, 日照强, 昼夜温差大",
    },
    "tokyo": {
        "name": "东京", "name_en": "Tokyo",
        "lat": 35.6762, "lon": 139.6503,
        "tz": "Asia/Tokyo", "tz_offset": 9,
        "wu_station": "RJTT:9:JP",
        "region": "subtropical",
        "climate_notes": "亚热带季风, 梅雨/台风影响",
    },
    "toronto": {
        "name": "多伦多", "name_en": "Toronto",
        "lat": 43.6532, "lon": -79.3832,
        "tz": "America/Toronto", "tz_offset": -5,
        "wu_station": "CYYZ:9:CA",
        "region": "continental",
        "climate_notes": "湿润大陆性, 五大湖效应, 冬季严寒",
    },
    "paris": {
        "name": "巴黎", "name_en": "Paris",
        "lat": 48.8566, "lon": 2.3522,
        "tz": "Europe/Paris", "tz_offset": 1,
        "wu_station": "LFPG:9:FR",
        "region": "maritime",
        "climate_notes": "温带海洋性偏大陆, 温和湿润",
    },
    "hongkong": {
        "name": "香港", "name_en": "Hong Kong",
        "lat": 22.3193, "lon": 114.1694,
        "tz": "Asia/Hong_Kong", "tz_offset": 8,
        "wu_station": "VHHH:9:HK",
        "region": "tropical",
        "climate_notes": "亚热带季风, 高湿高温, 台风季",
    },
    "shanghai": {
        "name": "上海", "name_en": "Shanghai",
        "lat": 31.2304, "lon": 121.4737,
        "tz": "Asia/Shanghai", "tz_offset": 8,
        "wu_station": "ZSSS:9:CN",
        "region": "subtropical",
        "climate_notes": "亚热带季风, 梅雨, 冬冷夏热",
    },
}

CITY_IDS = list(CITIES.keys())

# 地区 → GBR 模型超参数 (v5 针对胜率优化)
REGION_MODEL_PARAMS = {
    "continental": {
        "n_estimators": 400, "max_depth": 4, "learning_rate": 0.05,
        "subsample": 0.8, "min_samples_split": 8, "min_samples_leaf": 5,
    },
    "maritime": {
        "n_estimators": 350, "max_depth": 4, "learning_rate": 0.06,
        "subsample": 0.85, "min_samples_split": 6, "min_samples_leaf": 4,
    },
    "tropical": {
        "n_estimators": 300, "max_depth": 3, "learning_rate": 0.08,
        "subsample": 0.85, "min_samples_split": 6, "min_samples_leaf": 4,
    },
    "subtropical": {
        "n_estimators": 350, "max_depth": 4, "learning_rate": 0.06,
        "subsample": 0.8, "min_samples_split": 7, "min_samples_leaf": 4,
    },
    "semi_arid": {
        "n_estimators": 400, "max_depth": 4, "learning_rate": 0.05,
        "subsample": 0.75, "min_samples_split": 8, "min_samples_leaf": 5,
    },
}
