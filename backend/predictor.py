"""
多城市温度预测模块 v6
核心原则: 高预测胜率 > 回测全面拟合
策略: 4-模型真 Stacking (Ridge meta) + OOF 偏差修正 + XGBoost + 置信度衰减
"""

import numpy as np
import pandas as pd
import joblib
import os
import math
from datetime import date, timedelta
from sklearn.ensemble import (
    GradientBoostingRegressor, ExtraTreesRegressor, BaggingRegressor,
    HistGradientBoostingRegressor,
)
from sklearn.linear_model import Ridge
from sklearn.model_selection import TimeSeriesSplit
from sqlalchemy.orm import Session
from models import WeatherRecord, Prediction
from cities import CITIES, REGION_MODEL_PARAMS

try:
    from xgboost import XGBRegressor
    HAS_XGB = True
except (ImportError, OSError, Exception):
    HAS_XGB = False

MODEL_DIR = os.path.join(os.path.dirname(__file__), "models")
MODEL_VERSION = "v6"

COMMON_FEATURES = [
    "max_temp_lag1", "max_temp_lag2", "max_temp_lag3",
    "max_temp_lag5", "max_temp_lag7", "max_temp_lag14",
    "min_temp_lag1",
    "avg_temp_roll_3", "avg_temp_roll_7", "avg_temp_roll_14", "avg_temp_roll_30",
    "temp_range", "temp_range_roll_3",
    "temp_trend_3d", "temp_trend_7d", "temp_trend_14d",
    "temp_volatility_7d", "temp_volatility_14d",
    "max_temp_acceleration",
    "historical_mean", "historical_std", "temp_above_historical",
    "day_of_year", "year_cycle_sin", "year_cycle_cos",
    "daylight_hours", "solar_elevation_max",
    "lag1_pressure", "pressure_change_1d", "pressure_change_3d",
    "humidity_roll_3", "humidity_roll_7",
    "precip_roll_3",
    "lag1_max_wind", "wind_dir_cos", "wind_dir_sin",
    "radiation_roll_3",
]

REGION_FEATURES = {
    "continental": [
        "pressure_roll_7", "pressure_volatility_3d",
        "wind_chill_factor", "wind_speed_roll_7",
        "lag1_precipitation", "precip_roll_7",
        "temp_range_trend", "frontal_indicator",
        "humidity_change_1d",
        "min_temp_roll_3", "min_temp_roll_7",
        "wind_gust_factor", "thermal_inertia",
    ],
    "maritime": [
        "humidity_temp_ratio", "humidity_dominance",
        "wind_persistence_3d", "wind_speed_roll_7",
        "precip_roll_7", "lag1_precipitation",
        "pressure_roll_7",
        "radiation_roll_7", "radiation_anomaly",
        "dew_point_proxy",
        "humidity_change_1d", "humidity_volatility_3d",
        "lag1_evapotranspiration",
    ],
    "tropical": [
        "heat_index_proxy", "dew_point_proxy",
        "humidity_dominance", "humidity_temp_ratio",
        "precip_roll_7", "precip_intensity", "lag1_precipitation",
        "radiation_roll_7", "radiation_anomaly",
        "lag1_evapotranspiration", "lag1_radiation",
        "humidity_change_1d", "solar_efficiency",
    ],
    "subtropical": [
        "humidity_temp_ratio", "humidity_dominance",
        "precip_roll_7", "precip_intensity", "lag1_precipitation",
        "pressure_roll_7", "pressure_volatility_3d",
        "radiation_roll_7", "radiation_anomaly",
        "lag1_evapotranspiration", "lag1_radiation",
        "wind_speed_roll_7", "humidity_change_1d",
    ],
    "semi_arid": [
        "radiation_roll_7", "radiation_anomaly",
        "lag1_radiation", "lag1_evapotranspiration",
        "solar_efficiency",
        "temp_range_trend", "thermal_inertia",
        "pressure_roll_7", "pressure_volatility_3d",
        "wind_speed_roll_7", "wind_gust_factor",
        "humidity_change_1d", "humidity_volatility_3d",
    ],
}

FEATURE_CATEGORIES = {
    "温度惯性": [
        "max_temp_lag1", "max_temp_lag2", "max_temp_lag3", "max_temp_lag5",
        "max_temp_lag7", "max_temp_lag14", "min_temp_lag1",
        "avg_temp_roll_3", "avg_temp_roll_7", "avg_temp_roll_14", "avg_temp_roll_30",
        "temp_range", "temp_range_roll_3",
        "temp_trend_3d", "temp_trend_7d", "temp_trend_14d",
        "temp_volatility_7d", "temp_volatility_14d",
        "max_temp_acceleration",
        "temp_range_trend", "thermal_inertia",
        "min_temp_roll_3", "min_temp_roll_7",
    ],
    "历史基线": ["historical_mean", "historical_std", "temp_above_historical"],
    "季节/日照": [
        "day_of_year", "year_cycle_sin", "year_cycle_cos",
        "daylight_hours", "solar_elevation_max",
    ],
    "气压系统": [
        "lag1_pressure", "pressure_change_1d", "pressure_change_3d",
        "pressure_roll_7", "pressure_volatility_3d", "frontal_indicator",
    ],
    "湿度因子": [
        "humidity_roll_3", "humidity_roll_7",
        "humidity_dominance", "humidity_temp_ratio",
        "dew_point_proxy", "heat_index_proxy",
        "humidity_change_1d", "humidity_volatility_3d",
    ],
    "降水因子": [
        "precip_roll_3", "precip_roll_7",
        "lag1_precipitation", "precip_intensity",
    ],
    "风力因子": [
        "lag1_max_wind", "wind_dir_cos", "wind_dir_sin",
        "wind_chill_factor", "wind_persistence_3d",
        "wind_speed_roll_7", "wind_gust_factor",
    ],
    "辐射/蒸发": [
        "radiation_roll_3", "radiation_roll_7", "radiation_anomaly",
        "lag1_radiation", "lag1_evapotranspiration", "solar_efficiency",
    ],
}


def _model_path(city_id: str) -> str:
    os.makedirs(MODEL_DIR, exist_ok=True)
    return os.path.join(MODEL_DIR, f"{city_id}.pkl")


def _daylight_hours(lat: float, doy: int) -> float:
    lat_rad = math.radians(lat)
    decl = 23.45 * math.sin(math.radians(360 / 365 * (doy - 81)))
    decl_rad = math.radians(decl)
    cos_ha = -math.tan(lat_rad) * math.tan(decl_rad)
    cos_ha = max(-1.0, min(1.0, cos_ha))
    return round(2 * math.degrees(math.acos(cos_ha)) / 15, 2)


def _solar_elevation_max(lat: float, doy: int) -> float:
    decl = 23.45 * math.sin(math.radians(360 / 365 * (doy - 81)))
    return round(90 - abs(lat - decl), 2)


def get_city_features(city_id: str) -> list[str]:
    region = CITIES[city_id]["region"]
    return COMMON_FEATURES + REGION_FEATURES.get(region, [])


def build_feature_dataframe(records, city_id: str) -> pd.DataFrame:
    cfg = CITIES[city_id]
    lat = cfg["lat"]

    data = [{
        "date": r.date, "max_temp": r.max_temp, "min_temp": r.min_temp, "avg_temp": r.avg_temp,
        "avg_humidity": r.avg_humidity or 60, "avg_wind_speed": r.avg_wind_speed or 10,
        "avg_pressure": r.avg_pressure or 1013, "precipitation": r.precipitation or 0,
        "shortwave_radiation": r.shortwave_radiation or 10, "wind_direction": r.wind_direction or 0,
        "evapotranspiration": r.evapotranspiration or 1,
    } for r in records]
    df = pd.DataFrame(data).sort_values("date").reset_index(drop=True)
    if df.empty:
        return df

    doy = df["date"].apply(lambda d: d.timetuple().tm_yday)
    df["day_of_year"] = doy
    df["year_cycle_sin"] = np.sin(2 * np.pi * doy / 365.25)
    df["year_cycle_cos"] = np.cos(2 * np.pi * doy / 365.25)
    df["daylight_hours"] = doy.apply(lambda d: _daylight_hours(lat, d))
    df["solar_elevation_max"] = doy.apply(lambda d: _solar_elevation_max(lat, d))

    for lag in [1, 2, 3, 5, 7, 14]:
        df[f"max_temp_lag{lag}"] = df["max_temp"].shift(lag)
    df["min_temp_lag1"] = df["min_temp"].shift(1)

    for w in [3, 7, 14, 30]:
        df[f"avg_temp_roll_{w}"] = df["avg_temp"].rolling(w, min_periods=1).mean()
    for w in [3, 7]:
        df[f"min_temp_roll_{w}"] = df["min_temp"].rolling(w, min_periods=1).mean()

    df["temp_range"] = df["max_temp"] - df["min_temp"]
    df["temp_range_roll_3"] = df["temp_range"].rolling(3, min_periods=1).mean()
    df["temp_range_trend"] = df["temp_range"] - df["temp_range"].shift(3)
    for d in [3, 7, 14]:
        df[f"temp_trend_{d}d"] = df["max_temp"] - df["max_temp"].shift(d)
    df["temp_volatility_7d"] = df["max_temp"].rolling(7, min_periods=3).std()
    df["temp_volatility_14d"] = df["max_temp"].rolling(14, min_periods=5).std()
    df["max_temp_acceleration"] = df["temp_trend_3d"] - df["temp_trend_3d"].shift(3)
    df["thermal_inertia"] = df["avg_temp_roll_7"] - df["max_temp_lag1"]

    df["wind_dir_sin"] = np.sin(np.radians(df["wind_direction"]))
    df["wind_dir_cos"] = np.cos(np.radians(df["wind_direction"]))
    df["lag1_max_wind"] = df["avg_wind_speed"].shift(1)
    df["wind_speed_roll_7"] = df["avg_wind_speed"].rolling(7, min_periods=1).mean()
    ws_r7 = df["wind_speed_roll_7"].replace(0, 0.01)
    df["wind_gust_factor"] = df["avg_wind_speed"] / ws_r7
    df["wind_persistence_3d"] = df["avg_wind_speed"].rolling(3, min_periods=1).std()
    df["wind_chill_factor"] = df["avg_wind_speed"] * np.where(df["avg_temp"] < 10, (10 - df["avg_temp"]) / 10, 0)

    df["lag1_pressure"] = df["avg_pressure"].shift(1)
    df["pressure_change_1d"] = df["avg_pressure"] - df["avg_pressure"].shift(1)
    df["pressure_change_3d"] = df["avg_pressure"] - df["avg_pressure"].shift(3)
    df["pressure_roll_7"] = df["avg_pressure"].rolling(7, min_periods=1).mean()
    df["pressure_volatility_3d"] = df["avg_pressure"].rolling(3, min_periods=2).std()
    df["frontal_indicator"] = df["pressure_change_1d"].abs() * df["avg_wind_speed"]

    df["lag1_precipitation"] = df["precipitation"].shift(1)
    for w in [3, 7]:
        df[f"precip_roll_{w}"] = df["precipitation"].rolling(w, min_periods=1).mean()
    precip_r3 = df["precip_roll_3"].replace(0, 0.01)
    df["precip_intensity"] = df["precipitation"] / precip_r3

    for w in [3, 7]:
        df[f"humidity_roll_{w}"] = df["avg_humidity"].rolling(w, min_periods=1).mean()
    df["humidity_change_1d"] = df["avg_humidity"] - df["avg_humidity"].shift(1)
    df["humidity_volatility_3d"] = df["avg_humidity"].rolling(3, min_periods=2).std()
    df["humidity_temp_ratio"] = df["avg_humidity"] / (df["avg_temp"].abs() + 1)
    df["humidity_dominance"] = df["humidity_roll_7"] / 100 * df["avg_temp"]
    df["heat_index_proxy"] = df["avg_humidity"] * df["max_temp"] / 100
    df["dew_point_proxy"] = df["avg_temp"] - (100 - df["avg_humidity"]) / 5

    df["lag1_radiation"] = df["shortwave_radiation"].shift(1)
    df["lag1_evapotranspiration"] = df["evapotranspiration"].shift(1)
    df["radiation_roll_3"] = df["shortwave_radiation"].rolling(3, min_periods=1).mean()
    df["radiation_roll_7"] = df["shortwave_radiation"].rolling(7, min_periods=1).mean()
    df["radiation_anomaly"] = df["shortwave_radiation"] - df["radiation_roll_7"]
    dl = df["daylight_hours"].replace(0, 0.01)
    df["solar_efficiency"] = df["shortwave_radiation"] / dl

    hist_mean, hist_std = {}, {}
    for _, row in df.iterrows():
        d = row["day_of_year"]
        same = df[(df["day_of_year"] >= d - 7) & (df["day_of_year"] <= d + 7) & (df["date"] < row["date"])]
        prev = df[df["date"] < row["date"]]
        hist_mean[row["date"]] = same["max_temp"].mean() if len(same) > 0 else (prev["max_temp"].mean() if len(prev) > 0 else 15)
        hist_std[row["date"]] = same["max_temp"].std() if len(same) > 1 else 5.0
    df["historical_mean"] = df["date"].map(hist_mean)
    df["historical_std"] = df["date"].map(hist_std)
    df["temp_above_historical"] = df["max_temp"] - df["historical_mean"]

    return df


# ════════════════ v5 核心: 多模型集成训练 ════════════════

def _build_time_weights(n: int, half_life: float = 180.0) -> np.ndarray:
    """指数时间衰减权重: 越近的数据权重越高, half_life 控制衰减速度"""
    t = np.arange(n, dtype=float)
    w = np.exp(-np.log(2) * (n - 1 - t) / half_life)
    return w / w.mean()


def _make_models(region: str) -> dict:
    """为每种地区构建 4 个差异化模型
    GBR:  经典梯度提升, 主力模型
    HGBR: HistGradientBoosting, 自动处理缺失值, 更快更正则化
    ETR:  ExtraTrees, 随机性更强, 降低过拟合
    XGB:  XGBoost, 更强的正则化和缺失值处理
    """
    rp = REGION_MODEL_PARAMS.get(region, REGION_MODEL_PARAMS["continental"])

    gbr = GradientBoostingRegressor(
        n_estimators=rp["n_estimators"], max_depth=rp["max_depth"],
        learning_rate=rp["learning_rate"], subsample=rp["subsample"],
        min_samples_split=rp["min_samples_split"],
        min_samples_leaf=rp["min_samples_leaf"],
        random_state=42,
    )
    hgbr = HistGradientBoostingRegressor(
        max_iter=rp["n_estimators"] + 150,
        max_depth=rp["max_depth"] - 1,
        learning_rate=rp["learning_rate"] * 0.6,
        l2_regularization=2.0,
        min_samples_leaf=max(rp["min_samples_leaf"] * 4, 10),
        max_bins=128,
        early_stopping=True,
        validation_fraction=0.1,
        n_iter_no_change=20,
        random_state=42,
    )
    etr = ExtraTreesRegressor(
        n_estimators=rp["n_estimators"] + 300,
        max_depth=rp["max_depth"] + 3,
        min_samples_split=rp["min_samples_split"] * 2,
        min_samples_leaf=rp["min_samples_leaf"] * 2,
        max_features=0.6,
        random_state=42,
        n_jobs=-1,
    )
    models = {"GBR": gbr, "HGBR": hgbr, "ETR": etr}

    if HAS_XGB:
        xgb = XGBRegressor(
            n_estimators=rp["n_estimators"] + 100,
            max_depth=rp["max_depth"],
            learning_rate=rp["learning_rate"] * 0.8,
            subsample=rp["subsample"],
            colsample_bytree=0.7,
            reg_alpha=0.5,
            reg_lambda=2.0,
            min_child_weight=max(rp["min_samples_leaf"], 5),
            random_state=42,
            n_jobs=-1,
            verbosity=0,
        )
        models["XGB"] = xgb

    return models


def _timeseries_cv_evaluate(models: dict, X, y, sample_weight, n_splits=5):
    """时序交叉验证: 只用过去预测未来, 按 ±1°C/±2°C 胜率评价"""
    tscv = TimeSeriesSplit(n_splits=n_splits)
    results = {name: {"maes": [], "within1": [], "within2": []} for name in models}

    for train_idx, test_idx in tscv.split(X):
        X_tr, X_te = X[train_idx], X[test_idx]
        y_tr, y_te = y[train_idx], y[test_idx]
        w_tr = sample_weight[train_idx] if sample_weight is not None else None

        for name, model in models.items():
            try:
                model_clone = _clone_model(model)
                _fit_with_weight(model_clone, X_tr, y_tr, w_tr)
                y_pred = model_clone.predict(X_te)
                errors = np.abs(y_pred - y_te)
                results[name]["maes"].append(float(np.mean(errors)))
                results[name]["within1"].append(float(np.mean(errors <= 1)))
                results[name]["within2"].append(float(np.mean(errors <= 2)))
            except Exception:
                results[name]["maes"].append(999)
                results[name]["within1"].append(0)
                results[name]["within2"].append(0)

    cv_summary = {}
    for name, r in results.items():
        cv_summary[name] = {
            "mae": round(np.mean(r["maes"]), 3),
            "within_1c": round(np.mean(r["within1"]) * 100, 1),
            "within_2c": round(np.mean(r["within2"]) * 100, 1),
        }
    return cv_summary


def _clone_model(model):
    from sklearn.base import clone
    return clone(model)


def _fit_with_weight(model, X, y, sample_weight=None):
    """HistGradientBoosting 和 ExtraTrees 的 sample_weight 支持不同"""
    try:
        model.fit(X, y, sample_weight=sample_weight)
    except TypeError:
        model.fit(X, y)


def _select_features(X, y, feature_cols, model, threshold=0.005, min_features=15):
    """激进特征筛选: 去掉噪声特征, 只保留有效信号, 提升泛化
    经验证 15 维效果优于 30~50 维"""
    model_tmp = _clone_model(model)
    model_tmp.fit(X, y)
    imp = model_tmp.feature_importances_
    mask = imp >= threshold
    if mask.sum() < min_features:
        top_idx = np.argsort(imp)[-min_features:]
        mask = np.zeros(len(imp), dtype=bool)
        mask[top_idx] = True
    selected = [f for f, m in zip(feature_cols, mask) if m]
    return selected


def _compute_bias_correction(y_true, y_pred, window=14):
    """基于最近 window 天误差的偏差修正值"""
    if len(y_true) < 5:
        return 0.0
    recent_errors = y_pred[-window:] - y_true[-window:]
    bias = float(np.median(recent_errors))
    bias = max(-2.0, min(2.0, bias))
    return round(bias, 3)


def train_model(db: Session, city_id: str) -> dict:
    cfg = CITIES[city_id]
    region = cfg["region"]
    all_feature_cols = get_city_features(city_id)

    records = db.query(WeatherRecord).filter(
        WeatherRecord.city == city_id
    ).order_by(WeatherRecord.date).all()
    if len(records) < 60:
        return {"error": f"{cfg['name']}数据不足({len(records)}天), 需至少60天"}

    df = build_feature_dataframe(records, city_id)
    df = df.dropna(subset=all_feature_cols + ["max_temp"])
    if len(df) < 30:
        return {"error": f"特征构建后数据不足({len(df)}条)"}

    X_all = df[all_feature_cols].values
    y_all = df["max_temp"].values
    sample_weight = _build_time_weights(len(y_all), half_life=200.0)

    # Step 1: 特征筛选 — 用 GBR 快速评估, 去除噪声特征
    ref_model = GradientBoostingRegressor(
        n_estimators=150, max_depth=4, learning_rate=0.1,
        random_state=42, subsample=0.8,
    )
    selected_features = _select_features(X_all, y_all, all_feature_cols, ref_model)
    X = df[selected_features].values

    # Step 2: 构建 4 个差异化模型
    models = _make_models(region)

    # Step 3: OOF (Out-of-Fold) 预测 — 真正的 Stacking 基础
    n_splits = min(5, max(3, len(df) // 100))
    tscv = TimeSeriesSplit(n_splits=n_splits)
    oof_preds = {name: np.full(len(y_all), np.nan) for name in models}

    for train_idx, test_idx in tscv.split(X):
        X_tr, X_te = X[train_idx], X[test_idx]
        y_tr = y_all[train_idx]
        w_tr = sample_weight[train_idx] if sample_weight is not None else None
        for name, model in models.items():
            m = _clone_model(model)
            _fit_with_weight(m, X_tr, y_tr, w_tr)
            oof_preds[name][test_idx] = m.predict(X_te)

    # Step 4: 用 OOF 预测训练 Ridge 元学习器（真 Stacking）
    oof_mask = ~np.isnan(oof_preds[list(models.keys())[0]])
    oof_X = np.column_stack([oof_preds[name][oof_mask] for name in models])
    oof_y = y_all[oof_mask]

    meta_model = Ridge(alpha=1.0)
    meta_model.fit(oof_X, oof_y)

    # 从 meta 权重推导集成权重（用于可解释性）
    raw_w = np.abs(meta_model.coef_)
    w_sum = raw_w.sum() if raw_w.sum() > 0 else 1.0
    weights = {name: round(float(raw_w[i] / w_sum), 3) for i, name in enumerate(models)}

    # Step 5: OOF 偏差修正（不用训练集残差，防止信息泄漏）
    oof_ensemble = meta_model.predict(oof_X)
    oof_residuals = oof_ensemble - oof_y
    # 用最后 14 个 OOF 样本的中位残差
    bias_window = min(14, len(oof_residuals))
    bias_correction = float(np.clip(np.median(oof_residuals[-bias_window:]), -2.0, 2.0))

    # Step 6: 时序 CV 评估（用 OOF 结果）
    cv_results = {}
    for name in models:
        preds_valid = oof_preds[name][oof_mask]
        errs = np.abs(preds_valid - oof_y)
        cv_results[name] = {
            "mae": round(float(np.mean(errs)), 2),
            "within_1c": round(float(np.mean(errs <= 1.0) * 100), 1),
            "within_2c": round(float(np.mean(errs <= 2.0) * 100), 1),
        }
    # 集成的 OOF 评估
    ens_errs = np.abs(oof_ensemble - oof_y)
    cv_results["ensemble"] = {
        "mae": round(float(np.mean(ens_errs)), 2),
        "within_1c": round(float(np.mean(ens_errs <= 1.0) * 100), 1),
        "within_2c": round(float(np.mean(ens_errs <= 2.0) * 100), 1),
    }

    # Step 7: 在全量数据上训练最终模型
    final_models = {}
    importances_ensemble = np.zeros(len(selected_features))
    for name, model in models.items():
        m = _clone_model(model)
        _fit_with_weight(m, X, y_all, sample_weight)
        final_models[name] = m
        if hasattr(m, 'feature_importances_'):
            importances_ensemble += m.feature_importances_ * weights.get(name, 0.25)

    # Step 8: 总体评估
    final_oof_preds = np.column_stack([final_models[name].predict(X) for name in models])
    y_pred_train = meta_model.predict(final_oof_preds)
    ensemble_errors = np.abs(y_pred_train - y_all)
    overall_mae = round(float(np.mean(ensemble_errors)), 2)

    importances = dict(zip(selected_features, importances_ensemble.tolist()))
    cat_imp = {}
    for cat, feats in FEATURE_CATEGORIES.items():
        val = sum(importances.get(f, 0) for f in feats)
        if val > 0:
            cat_imp[cat] = round(val * 100, 1)

    best_cv = min(cv_results.values(), key=lambda x: x["mae"])

    saved = {
        "models": final_models,
        "meta_model": meta_model,
        "weights": weights,
        "importances": importances,
        "category_importance": cat_imp,
        "feature_cols": selected_features,
        "all_feature_cols": all_feature_cols,
        "region": region,
        "bias_correction": bias_correction,
        "cv_results": cv_results,
        "model_version": MODEL_VERSION,
    }
    joblib.dump(saved, _model_path(city_id))

    return {
        "status": "success", "city": city_id, "region": region,
        "n_features_total": len(all_feature_cols),
        "n_features_selected": len(selected_features),
        "records_used": len(df),
        "ensemble_weights": weights,
        "cv_results": cv_results,
        "cv_mae": best_cv["mae"],
        "cv_within_1c": best_cv["within_1c"],
        "cv_within_2c": best_cv["within_2c"],
        "train_mae": overall_mae,
        "bias_correction": bias_correction,
        "category_importance": cat_imp,
    }


def train_all_cities(db: Session) -> dict:
    results = {}
    for city_id in CITIES:
        results[city_id] = train_model(db, city_id)
        r = results[city_id]
        if r.get("status") == "success":
            w = r.get("ensemble_weights", {})
            w_str = " ".join(f"{k}:{v}" for k, v in w.items())
            print(
                f"[v5] {CITIES[city_id]['name']:4s} "
                f"feat={r['n_features_selected']}/{r['n_features_total']} "
                f"CV-MAE={r['cv_mae']} ±1°C={r['cv_within_1c']}% ±2°C={r['cv_within_2c']}% "
                f"bias={r['bias_correction']:+.2f} W=[{w_str}]"
            )
        else:
            print(f"[v5] {CITIES[city_id]['name']:4s} {r.get('error','')}")
    return results


def get_feature_analysis(city_id: str) -> dict | None:
    path = _model_path(city_id)
    if not os.path.exists(path):
        return None
    saved = joblib.load(path)
    importances = saved.get("importances", {})
    feature_cols = saved.get("feature_cols", [])
    top = sorted(importances.items(), key=lambda x: x[1], reverse=True)[:20]
    return {
        "city": city_id,
        "city_name": CITIES[city_id]["name"],
        "region": saved.get("region", ""),
        "climate_notes": CITIES[city_id].get("climate_notes", ""),
        "total_features": len(feature_cols),
        "top_features": [{"name": n, "importance": round(v * 100, 2)} for n, v in top],
        "category_importance": saved.get("category_importance", {}),
        "feature_categories": FEATURE_CATEGORIES,
        "ensemble_weights": saved.get("weights", {}),
        "cv_results": saved.get("cv_results", {}),
        "bias_correction": saved.get("bias_correction", 0),
    }


def _ensemble_predict(saved, X):
    """用真 Stacking 集成预测 + 偏差修正"""
    models = saved["models"]
    bias = saved.get("bias_correction", 0)
    meta = saved.get("meta_model")

    base_preds = np.column_stack([m.predict(X) for m in models.values()])

    if meta is not None:
        pred = meta.predict(base_preds)
    else:
        # 兼容旧模型：加权平均
        weights = saved.get("weights", {})
        pred = np.zeros(X.shape[0])
        for i, name in enumerate(models):
            pred += base_preds[:, i] * weights.get(name, 1.0 / len(models))

    pred -= bias
    return pred


def predict_future(db: Session, city_id: str, days: int = 7) -> list[dict]:
    path = _model_path(city_id)
    if not os.path.exists(path):
        return []
    saved = joblib.load(path)
    feature_cols = saved["feature_cols"]
    cfg = CITIES[city_id]
    lat = cfg["lat"]

    records = db.query(WeatherRecord).filter(
        WeatherRecord.city == city_id
    ).order_by(WeatherRecord.date).all()
    if not records:
        return []

    df = build_feature_dataframe(records, city_id)
    if df.empty:
        return []
    last_row = df.iloc[-1]
    last_date = last_row["date"]
    recent = df.tail(30).to_dict("list")

    def rm(lst, w):
        s = lst[-min(w, len(lst)):]
        return np.mean(s) if s else 0

    def rstd(lst, w):
        s = lst[-min(w, len(lst)):]
        return np.std(s) if len(s) > 1 else 0

    predictions = []
    for i in range(1, days + 1):
        pd_ = last_date + timedelta(days=i)
        doy = pd_.timetuple().tm_yday
        f = {}

        f["day_of_year"] = doy
        f["year_cycle_sin"] = np.sin(2 * np.pi * doy / 365.25)
        f["year_cycle_cos"] = np.cos(2 * np.pi * doy / 365.25)
        f["daylight_hours"] = _daylight_hours(lat, doy)
        f["solar_elevation_max"] = _solar_elevation_max(lat, doy)

        for w in [3, 7, 14, 30]:
            f[f"avg_temp_roll_{w}"] = rm(recent["avg_temp"], w)
        mx = recent["max_temp"]
        mn = recent["min_temp"]

        for lag in [1, 2, 3, 5, 7, 14]:
            f[f"max_temp_lag{lag}"] = mx[-lag] if len(mx) >= lag else (mx[-1] if mx else 10)
        f["min_temp_lag1"] = mn[-1] if mn else 0

        f["temp_range"] = mx[-1] - mn[-1] if mx and mn else 8
        tr_list = [mx[-j] - mn[-j] for j in range(1, min(4, len(mx) + 1))] if mx and mn else [8]
        f["temp_range_roll_3"] = np.mean(tr_list[:3])
        f["temp_range_trend"] = tr_list[0] - tr_list[2] if len(tr_list) >= 3 else 0
        for d in [3, 7, 14]:
            f[f"temp_trend_{d}d"] = mx[-1] - mx[-d] if len(mx) >= d else 0
        f["temp_volatility_7d"] = rstd(mx, 7)
        f["temp_volatility_14d"] = rstd(mx, 14)
        t3d = mx[-1] - mx[-3] if len(mx) >= 3 else 0
        t3d_prev = mx[-3] - mx[-6] if len(mx) >= 6 else 0
        f["max_temp_acceleration"] = t3d - t3d_prev
        f["thermal_inertia"] = f["avg_temp_roll_7"] - mx[-1] if mx else 0

        for w in [3, 7]:
            f[f"min_temp_roll_{w}"] = rm(mn, w)

        hist = df[(df["day_of_year"] >= doy - 7) & (df["day_of_year"] <= doy + 7)]
        f["historical_mean"] = hist["max_temp"].mean() if len(hist) > 0 else rm(mx, 30)
        f["historical_std"] = hist["max_temp"].std() if len(hist) > 1 else 5.0
        f["temp_above_historical"] = mx[-1] - f["historical_mean"] if mx else 0

        ws_list = recent.get("avg_wind_speed", [10])
        f["lag1_max_wind"] = ws_list[-1]
        f["wind_dir_sin"] = last_row.get("wind_dir_sin", 0)
        f["wind_dir_cos"] = last_row.get("wind_dir_cos", 1)
        f["wind_speed_roll_7"] = rm(ws_list, 7)
        ws_r7 = max(f["wind_speed_roll_7"], 0.01)
        f["wind_gust_factor"] = ws_list[-1] / ws_r7
        f["wind_persistence_3d"] = rstd(ws_list, 3)
        avg_t = rm(recent.get("avg_temp", [15]), 3)
        f["wind_chill_factor"] = ws_list[-1] * max(0, (10 - avg_t) / 10) if avg_t < 10 else 0

        p_list = recent.get("avg_pressure", [1013])
        f["lag1_pressure"] = p_list[-1]
        f["pressure_change_1d"] = p_list[-1] - p_list[-2] if len(p_list) >= 2 else 0
        f["pressure_change_3d"] = p_list[-1] - p_list[-3] if len(p_list) >= 3 else 0
        f["pressure_roll_7"] = rm(p_list, 7)
        f["pressure_volatility_3d"] = rstd(p_list, 3)
        f["frontal_indicator"] = abs(f["pressure_change_1d"]) * ws_list[-1]

        pr_list = recent.get("precipitation", [0])
        f["lag1_precipitation"] = pr_list[-1]
        for w in [3, 7]:
            f[f"precip_roll_{w}"] = rm(pr_list, w)
        pr3 = max(f["precip_roll_3"], 0.01)
        f["precip_intensity"] = pr_list[-1] / pr3

        h_list = recent.get("avg_humidity", [60])
        avg_h = rm(h_list, 3)
        for w in [3, 7]:
            f[f"humidity_roll_{w}"] = rm(h_list, w)
        f["humidity_change_1d"] = h_list[-1] - h_list[-2] if len(h_list) >= 2 else 0
        f["humidity_volatility_3d"] = rstd(h_list, 3)
        f["humidity_temp_ratio"] = avg_h / (abs(avg_t) + 1)
        f["humidity_dominance"] = f["humidity_roll_7"] / 100 * avg_t
        f["heat_index_proxy"] = avg_h * mx[-1] / 100 if mx else 0
        f["dew_point_proxy"] = avg_t - (100 - avg_h) / 5

        rad_list = recent.get("shortwave_radiation", [10])
        f["lag1_radiation"] = rad_list[-1]
        f["lag1_evapotranspiration"] = recent.get("evapotranspiration", [1])[-1]
        f["radiation_roll_3"] = rm(rad_list, 3)
        f["radiation_roll_7"] = rm(rad_list, 7)
        f["radiation_anomaly"] = rad_list[-1] - f["radiation_roll_7"]
        dlh = max(f["daylight_hours"], 0.01)
        f["solar_efficiency"] = rad_list[-1] / dlh

        X_pred = np.array([[f.get(c, 0) for c in feature_cols]])
        X_pred = np.nan_to_num(X_pred, nan=0)
        pt = round(float(_ensemble_predict(saved, X_pred)[0]), 1)

        # 多日预测置信度衰减：每多一天，向近期均值回归一点
        if i > 1:
            recent_mean = rm(recent["max_temp"], 7)
            decay = min(0.15 * (i - 1), 0.5)  # 第2天衰减15%, 第3天30%, 最多50%
            pt = round(pt * (1 - decay) + recent_mean * decay, 1)

        predictions.append({"date": pd_.isoformat(), "predicted_max_temp": pt, "confidence_decay": round(1 - min(0.15 * (i - 1), 0.5), 2) if i > 1 else 1.0})
        recent["max_temp"].append(pt)
        recent["min_temp"].append(pt - f["temp_range"])
        recent["avg_temp"].append(pt - f["temp_range"] / 2)

    for p in predictions:
        d = date.fromisoformat(p["date"])
        ex = db.query(Prediction).filter(
            Prediction.city == city_id, Prediction.date == d,
            Prediction.model_version == MODEL_VERSION,
        ).first()
        if ex:
            ex.predicted_max_temp = p["predicted_max_temp"]
        else:
            db.add(Prediction(
                city=city_id, date=d,
                predicted_max_temp=p["predicted_max_temp"],
                model_version=MODEL_VERSION,
            ))
    db.commit()
    return predictions
