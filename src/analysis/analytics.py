"""Statistical analysis, correlation engine, and time-series forecasting for IoT sensor data."""

from datetime import datetime, timedelta
import math
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.stats import rankdata
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.preprocessing import StandardScaler

METRICS = ["temperature", "humidity", "pressure"]
METRIC_LABELS = {
    "temperature": "温度 (℃)",
    "humidity": "相对湿度 (%RH)",
    "pressure": "气压 (hPa)",
}


def _parse_ts(ts_str: str) -> datetime:
    return datetime.strptime(ts_str[:19], "%Y-%m-%dT%H:%M:%S")


def _rankdata(arr: np.ndarray) -> np.ndarray:
    return rankdata(arr, method="average")


def _pearson(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 3 or np.std(x) == 0 or np.std(y) == 0:
        return 0.0
    return float(np.corrcoef(x, y)[0, 1])


def _spearman(x: np.ndarray, y: np.ndarray) -> float:
    return _pearson(_rankdata(x), _rankdata(y))


def compute_history_overview(rows: List[Dict], ma_window: int = 12, max_points: int = 1500) -> Dict:
    """Compute descriptive stats, moving averages, and downsampled series for smooth charting."""
    if not rows:
        return {"count": 0, "stats": {}, "series": {}, "diurnal": {}}

    ts_list = [r["timestamp"] for r in rows]
    temps = np.array([r["temperature"] for r in rows], dtype=float)
    hums = np.array([r["humidity"] for r in rows], dtype=float)
    press = np.array([r["pressure"] for r in rows], dtype=float)

    def _desc(arr: np.ndarray) -> Dict:
        return {
            "count": int(len(arr)),
            "mean": round(float(np.mean(arr)), 2),
            "std": round(float(np.std(arr)), 2),
            "min": round(float(np.min(arr)), 2),
            "p25": round(float(np.percentile(arr, 25)), 2),
            "median": round(float(np.median(arr)), 2),
            "p75": round(float(np.percentile(arr, 75)), 2),
            "max": round(float(np.max(arr)), 2),
        }

    def _moving_avg(arr: np.ndarray, w: int) -> np.ndarray:
        w = max(1, min(w, len(arr)))
        if w == 1:
            return arr
        kernel = np.ones(w) / w
        pad_left = w // 2
        pad_right = w - 1 - pad_left
        padded = np.pad(arr, (pad_left, pad_right), mode="edge")
        return np.convolve(padded, kernel, mode="valid")

    t_ma = _moving_avg(temps, ma_window)
    h_ma = _moving_avg(hums, ma_window)
    p_ma = _moving_avg(press, ma_window)

    # Diurnal 24-hour cycle profile
    hour_buckets: Dict[int, Dict[str, List[float]]] = {
        h: {"temperature": [], "humidity": [], "pressure": []} for h in range(24)
    }
    for r in rows:
        try:
            hr = int(r["timestamp"][11:13])
            if 0 <= hr < 24:
                hour_buckets[hr]["temperature"].append(r["temperature"])
                hour_buckets[hr]["humidity"].append(r["humidity"])
                hour_buckets[hr]["pressure"].append(r["pressure"])
        except Exception:
            pass

    diurnal = {
        "hours": [f"{h:02d}:00" for h in range(24)],
        "temperature": [
            round(float(np.mean(hour_buckets[h]["temperature"])), 2) if hour_buckets[h]["temperature"] else None
            for h in range(24)
        ],
        "humidity": [
            round(float(np.mean(hour_buckets[h]["humidity"])), 2) if hour_buckets[h]["humidity"] else None
            for h in range(24)
        ],
        "pressure": [
            round(float(np.mean(hour_buckets[h]["pressure"])), 2) if hour_buckets[h]["pressure"] else None
            for h in range(24)
        ],
    }

    # Uniform stride downsampling when total points > max_points
    n = len(rows)
    if n > max_points:
        idxs = np.linspace(0, n - 1, max_points, dtype=int)
    else:
        idxs = np.arange(n, dtype=int)

    return {
        "count": n,
        "displayed_count": int(len(idxs)),
        "start_time": ts_list[0],
        "end_time": ts_list[-1],
        "ma_window": ma_window,
        "stats": {
            "temperature": _desc(temps),
            "humidity": _desc(hums),
            "pressure": _desc(press),
        },
        "series": {
            "timestamps": [ts_list[i].replace("T", " ") for i in idxs],
            "temperature": [round(float(temps[i]), 2) for i in idxs],
            "humidity": [round(float(hums[i]), 2) for i in idxs],
            "pressure": [round(float(press[i]), 2) for i in idxs],
            "temperature_ma": [round(float(t_ma[i]), 2) for i in idxs],
            "humidity_ma": [round(float(h_ma[i]), 2) for i in idxs],
            "pressure_ma": [round(float(p_ma[i]), 2) for i in idxs],
        },
        "diurnal": diurnal,
    }


def compute_correlation_analysis(rows: List[Dict], max_scatter: int = 800) -> Dict:
    """Compute Pearson/Spearman matrices, pairwise linear regression, and analytical conclusions."""
    if len(rows) < 5:
        return {"error": "数据量不足（至少需要 5 条记录）进行相关性分析"}

    data = {
        "temperature": np.array([r["temperature"] for r in rows], dtype=float),
        "humidity": np.array([r["humidity"] for r in rows], dtype=float),
        "pressure": np.array([r["pressure"] for r in rows], dtype=float),
    }

    pearson_matrix = []
    spearman_matrix = []
    for i, m1 in enumerate(METRICS):
        p_row = []
        s_row = []
        for j, m2 in enumerate(METRICS):
            p_val = round(_pearson(data[m1], data[m2]), 4)
            s_val = round(_spearman(data[m1], data[m2]), 4)
            p_row.append(p_val)
            s_row.append(s_val)
        pearson_matrix.append(p_row)
        spearman_matrix.append(s_row)

    n = len(rows)
    if n > max_scatter:
        sample_idx = np.linspace(0, n - 1, max_scatter, dtype=int)
    else:
        sample_idx = np.arange(n, dtype=int)

    pairs = {}
    for x_name, y_name in [
        ("temperature", "humidity"),
        ("temperature", "pressure"),
        ("humidity", "pressure"),
    ]:
        x = data[x_name]
        y = data[y_name]
        slope, intercept = np.polyfit(x, y, 1)
        r = _pearson(x, y)
        r2 = r * r
        x_min, x_max = float(np.min(x)), float(np.max(x))
        pts = [[round(float(x[i]), 2), round(float(y[i]), 2)] for i in sample_idx]
        reg_line = [
            [round(x_min, 2), round(float(slope * x_min + intercept), 2)],
            [round(x_max, 2), round(float(slope * x_max + intercept), 2)],
        ]
        pairs[f"{x_name}_vs_{y_name}"] = {
            "x_metric": x_name,
            "y_metric": y_name,
            "x_label": METRIC_LABELS[x_name],
            "y_label": METRIC_LABELS[y_name],
            "pearson_r": round(r, 4),
            "spearman_rho": round(_spearman(x, y), 4),
            "r2": round(r2, 4),
            "slope": round(float(slope), 4),
            "intercept": round(float(intercept), 4),
            "equation": f"y = {slope:.3f}x {'+' if intercept >= 0 else '-'} {abs(intercept):.2f}",
            "points": pts,
            "regression_line": reg_line,
        }

    # Build human-readable physical insights
    r_th = pearson_matrix[0][1]
    r_tp = pearson_matrix[0][2]
    r_hp = pearson_matrix[1][2]

    def _strength(r_val: float) -> str:
        a = abs(r_val)
        direction = "正相关" if r_val >= 0 else "负相关"
        if a >= 0.6:
            return f"显著{direction}"
        if a >= 0.3:
            return f"中等{direction}"
        if a >= 0.1:
            return f"弱{direction}"
        return "极弱相关/基本独立"

    insights = [
        f"温度与相对湿度呈{_strength(r_th)}（Pearson r = {r_th:.3f}）：气温升高时空气饱和水汽压增大，在水汽含量变化不大时相对湿度明显下降，符合日变化热力学规律。",
        f"温度与气压呈{_strength(r_tp)}（Pearson r = {r_tp:.3f}）：反映该区域受季节性天气系统与冷暖气团交替影响的耦合特征。",
        f"相对湿度与气压呈{_strength(r_hp)}（Pearson r = {r_hp:.3f}）：低压槽/阴雨过程常伴随高湿，高压晴朗天气往往湿度较低。",
    ]

    return {
        "count": n,
        "labels": [METRIC_LABELS[m] for m in METRICS],
        "metrics": METRICS,
        "pearson_matrix": pearson_matrix,
        "spearman_matrix": spearman_matrix,
        "pairs": pairs,
        "insights": insights,
    }


def _resample_hourly(rows: List[Dict], metric: str) -> Tuple[List[datetime], np.ndarray]:
    """Resample possibly irregular timestamps to a regular 1-hour grid via bucket averaging + causal forward fill."""
    buckets: Dict[datetime, List[float]] = {}
    for r in rows:
        if r.get("is_interpolated") or r.get("is_anomaly") or r.get("source") == "manual":
            continue
        dt = _parse_ts(r["timestamp"]).replace(minute=0, second=0, microsecond=0)
        val = r.get(metric)
        if val is not None:
            buckets.setdefault(dt, []).append(float(val))

    if not buckets:
        return [], np.array([])

    t_start = min(buckets.keys())
    t_end = max(buckets.keys())
    total_hours = int((t_end - t_start).total_seconds() // 3600) + 1
    if total_hours > 24 * 365 * 2:
        raise ValueError("数据跨度超过两年，请检查是否混入旧版手动数据，备份后清库并重新导入。")

    grid_dts = [t_start + timedelta(hours=h) for h in range(total_hours)]
    raw_vals = np.full(total_hours, np.nan, dtype=float)
    for idx, dt in enumerate(grid_dts):
        if dt in buckets:
            raw_vals[idx] = float(np.mean(buckets[dt]))

    # Carry only information available at prediction time. Never bridge long outages.
    indices = np.arange(total_hours)
    last = np.maximum.accumulate(np.where(np.isnan(raw_vals), 0, indices))
    if np.max(indices - last) > 24:
        raise ValueError("历史记录存在超过 24 小时的空档，请先导入完整历史数据。")
    return grid_dts, raw_vals[last]


def _build_feature_vector(history: List[float], dt: datetime, step_index: int) -> List[float]:
    """Construct lag, rolling-stat, and Fourier periodic features for hour `dt`."""
    n = len(history)

    def _lag(k: int) -> float:
        return history[n - k] if n >= k else history[0]

    l1 = _lag(1)
    l2 = _lag(2)
    l3 = _lag(3)
    l6 = _lag(6)
    l12 = _lag(12)
    l24 = _lag(24)
    l48 = _lag(48)

    recent_6 = history[max(0, n - 6):n]
    recent_24 = history[max(0, n - 24):n]
    mean_6 = float(np.mean(recent_6))
    mean_24 = float(np.mean(recent_24))
    std_24 = float(np.std(recent_24))
    diff_1 = l1 - l2
    diff_24 = l1 - l24

    hour = dt.hour
    doy = dt.timetuple().tm_yday
    feats = [
        l1, l2, l3, l6, l12, l24, l48,
        mean_6, mean_24, std_24, diff_1, diff_24,
        math.sin(2 * math.pi * hour / 24.0),
        math.cos(2 * math.pi * hour / 24.0),
        math.sin(4 * math.pi * hour / 24.0),
        math.cos(4 * math.pi * hour / 24.0),
        math.sin(6 * math.pi * hour / 24.0),
        math.cos(6 * math.pi * hour / 24.0),
        math.sin(2 * math.pi * doy / 365.25),
        math.cos(2 * math.pi * doy / 365.25),
        step_index / 1000.0,
    ]
    return feats


def _fit_models(X, y):
    scaler = StandardScaler().fit(X)
    ridge = Ridge(alpha=5.0).fit(scaler.transform(X), y)
    tree = HistGradientBoostingRegressor(
        max_iter=150, learning_rate=0.06, max_depth=5, min_samples_leaf=12, random_state=42
    ).fit(X, y)
    return scaler, ridge, tree


def _recursive(models, history, last_dt, hours, model_type, metric):
    scaler, ridge, tree = models
    buf = list(history)
    for step in range(1, hours + 1):
        dt = last_dt + timedelta(hours=step)
        fv = np.array([_build_feature_vector(buf, dt, len(buf))])
        if model_type == "ridge":
            pred = ridge.predict(scaler.transform(fv))[0]
        elif model_type == "gbr":
            pred = tree.predict(fv)[0]
        else:
            pred = 0.75 * ridge.predict(scaler.transform(fv))[0] + 0.25 * tree.predict(fv)[0]
        buf.append(float(np.clip(pred, 5, 100) if metric == "humidity" else pred))
    return np.array(buf[-hours:])


def run_forecast_and_fit(
    rows: List[Dict],
    metric: str = "temperature",
    model_type: str = "ensemble",
    test_ratio: float = 0.2,
    horizon_hours: int = 72,
) -> Dict:
    """
    Train forecasting model on hourly resampled series, evaluate fit on held-out validation window,
    and recursively predict future `horizon_hours` with a descriptive historical RMSE band.
    """
    if metric not in METRICS:
        return {"error": f"不支持的指标类型: {metric}"}

    try:
        grid_dts, values = _resample_hourly(rows, metric)
    except ValueError as exc:
        return {"error": str(exc)}
    horizon_hours = max(12, min(240, int(horizon_hours)))
    n_total = len(values)
    if n_total < 80 + horizon_hours:
        return {
            "error": f"小时重采样后仅有 {n_total} 个时间点（留出 {horizon_hours} 小时回测后至少需要 80 小时历史数据才能进行周期拟合与预测，请先接收或导入更多数据）。"
        }

    min_lag = 48
    X_list = []
    y_list = []
    sample_dts = []

    val_list = values.tolist()
    for t in range(min_lag, n_total):
        X_list.append(_build_feature_vector(val_list[:t], grid_dts[t], t))
        y_list.append(val_list[t])
        sample_dts.append(grid_dts[t])

    X = np.array(X_list, dtype=float)
    y = np.array(y_list, dtype=float)

    n_samples = len(y)
    test_ratio = max(0.1, min(0.4, float(test_ratio)))
    split_idx = max(24, int(n_samples * (1.0 - test_ratio)))

    X_train, y_train = X[:split_idx], y[:split_idx]
    X_test, y_test = X[split_idx:], y[split_idx:]

    scaler, ridge_model, gbr_model = _fit_models(X_train, y_train)
    pred_ridge_test = ridge_model.predict(scaler.transform(X_test))
    pred_ridge_train = ridge_model.predict(scaler.transform(X_train))
    pred_gbr_test = gbr_model.predict(X_test)
    pred_gbr_train = gbr_model.predict(X_train)

    if model_type == "ridge":
        y_pred_test = pred_ridge_test
        y_pred_train = pred_ridge_train
        model_label = "傅里叶周期 + 滞后岭回归 (Fourier-Lag Ridge)"
    elif model_type == "gbr":
        y_pred_test = pred_gbr_test
        y_pred_train = pred_gbr_train
        model_label = "直方图梯度提升回归树 (HistGradientBoosting)"
    else:
        y_pred_test = 0.75 * pred_ridge_test + 0.25 * pred_gbr_test
        y_pred_train = 0.75 * pred_ridge_train + 0.25 * pred_gbr_train
        model_label = "周期岭回归 + 梯度提升融合模型 (Ensemble)"

    # Clip humidity within physically valid [5, 100]
    if metric == "humidity":
        y_pred_test = np.clip(y_pred_test, 5.0, 100.0)
        y_pred_train = np.clip(y_pred_train, 5.0, 100.0)

    r2 = float(r2_score(y_test, y_pred_test))
    rmse = float(math.sqrt(mean_squared_error(y_test, y_pred_test)))
    mae = float(mean_absolute_error(y_test, y_pred_test))
    denom = np.where(np.abs(y_test) < 1e-3, 1.0, np.abs(y_test))
    mape = float(np.mean(np.abs((y_test - y_pred_test) / denom)) * 100.0)

    # Also compute both individual models' metrics for comparison table
    model_comparison = [
        {
            "model": "傅里叶周期+滞后岭回归 (Ridge)",
            "r2": round(float(r2_score(y_test, pred_ridge_test)), 4),
            "rmse": round(float(math.sqrt(mean_squared_error(y_test, pred_ridge_test))), 3),
            "mae": round(float(mean_absolute_error(y_test, pred_ridge_test)), 3),
        },
        {
            "model": "直方图梯度提升树 (HistGBR)",
            "r2": round(float(r2_score(y_test, pred_gbr_test)), 4),
            "rmse": round(float(math.sqrt(mean_squared_error(y_test, pred_gbr_test))), 3),
            "mae": round(float(mean_absolute_error(y_test, pred_gbr_test)), 3),
        },
        {
            "model": "双模型加权融合 (Ensemble)",
            "r2": round(float(r2_score(y_test, 0.75 * pred_ridge_test + 0.25 * pred_gbr_test)), 4),
            "rmse": round(float(math.sqrt(mean_squared_error(y_test, 0.75 * pred_ridge_test + 0.25 * pred_gbr_test))), 3),
            "mae": round(float(mean_absolute_error(y_test, 0.75 * pred_ridge_test + 0.25 * pred_gbr_test)), 3),
        },
    ]

    # Independent last-window evaluation. No observed values enter the recursive buffer.
    cut = n_total - horizon_hours
    past_models = _fit_models(X[:-horizon_hours], y[:-horizon_hours])
    held = _recursive(past_models, val_list[:cut], grid_dts[cut - 1], horizon_hours, model_type, metric)
    observed = {r["timestamp"][:13] for r in rows if not (
        r.get("is_interpolated") or r.get("is_anomaly") or r.get("source") == "manual"
    )}
    mask = np.array([dt.isoformat()[:13] in observed for dt in grid_dts[cut:]])
    actual = values[cut:]
    if mask.sum() < 2:
        return {"error": "留出时段实测点不足，请导入更多数据。"}
    errors = actual[mask] - held[mask]
    band = float(np.sqrt(np.mean(errors ** 2)))
    backtest = {
        "timestamps": [dt.strftime("%Y-%m-%d %H:%M") for dt in grid_dts[cut:]],
        "actual": [round(float(v), 2) if ok else None for v, ok in zip(actual, mask)],
        "predicted": held.round(2).tolist(),
        "observed": int(mask.sum()),
        "rmse": round(band, 3),
        "mae": round(float(np.mean(np.abs(errors))), 3),
        "r2": round(float(r2_score(actual[mask], held[mask])), 4),
    }

    future = _recursive(_fit_models(X, y), val_list, grid_dts[-1], horizon_hours, model_type, metric)
    future_dts = [(grid_dts[-1] + timedelta(hours=h)).strftime("%Y-%m-%d %H:%M")
                  for h in range(1, horizon_hours + 1)]
    future_preds = future.round(2).tolist()
    lower, upper = future - band, future + band
    if metric == "humidity":
        lower, upper = np.maximum(lower, 5), np.minimum(upper, 100)
    future_lower, future_upper = lower.round(2).tolist(), upper.round(2).tolist()
    residuals = y_test - y_pred_test

    # Build unified timeline for plotting (last ~360h of train + full test + future horizon for crisp visual)
    train_tail_start = max(0, split_idx - 240)
    plot_ts: List[str] = []
    plot_actual: List[Optional[float]] = []
    plot_fit: List[Optional[float]] = []
    plot_future: List[Optional[float]] = []
    plot_ci_low: List[Optional[float]] = []
    plot_ci_band: List[Optional[float]] = []

    for i in range(train_tail_start, split_idx):
        plot_ts.append(sample_dts[i].strftime("%Y-%m-%d %H:%M"))
        plot_actual.append(round(float(y[i]), 2))
        plot_fit.append(round(float(y_pred_train[i]), 2))
        plot_future.append(None)
        plot_ci_low.append(None)
        plot_ci_band.append(None)

    split_time_label = sample_dts[split_idx].strftime("%Y-%m-%d %H:%M")

    for i in range(len(y_test)):
        plot_ts.append(sample_dts[split_idx + i].strftime("%Y-%m-%d %H:%M"))
        plot_actual.append(round(float(y_test[i]), 2))
        plot_fit.append(round(float(y_pred_test[i]), 2))
        plot_future.append(None)
        plot_ci_low.append(None)
        plot_ci_band.append(None)

    forecast_start_label = future_dts[0]

    # Bridge last actual point into future line visually
    if plot_future:
        plot_future[-1] = plot_actual[-1]

    for j in range(len(future_dts)):
        plot_ts.append(future_dts[j])
        plot_actual.append(None)
        plot_fit.append(None)
        plot_future.append(future_preds[j])
        plot_ci_low.append(future_lower[j])
        plot_ci_band.append(round(future_upper[j] - future_lower[j], 2))

    # Residual histogram bins
    hist_counts, hist_edges = np.histogram(residuals, bins=16)
    residual_hist = {
        "bins": [f"{hist_edges[k]:.2f}~{hist_edges[k+1]:.2f}" for k in range(len(hist_counts))],
        "counts": [int(c) for c in hist_counts],
    }

    return {
        "metric": metric,
        "metric_label": METRIC_LABELS[metric],
        "model_type": model_type,
        "model_label": model_label,
        "hourly_points": n_total,
        "train_points": int(len(y_train)),
        "test_points": int(len(y_test)),
        "horizon_hours": horizon_hours,
        "split_time": split_time_label,
        "forecast_start": forecast_start_label,
        "backtest": backtest,
        "metrics": {
            "r2": round(r2, 4),
            "rmse": round(rmse, 3),
            "mae": round(mae, 3),
            "mape": round(mape, 2),
        },
        "model_comparison": model_comparison,
        "chart": {
            "timestamps": plot_ts,
            "actual": plot_actual,
            "fitted": plot_fit,
            "future": plot_future,
            "ci_low": plot_ci_low,
            "ci_band": plot_ci_band,
        },
        "future_summary": {
            "start": future_dts[0],
            "end": future_dts[-1],
            "mean": round(float(np.mean(future_preds)), 2),
            "min": round(float(np.min(future_preds)), 2),
            "max": round(float(np.max(future_preds)), 2),
        },
        "residual_hist": residual_hist,
    }
