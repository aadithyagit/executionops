"""
anomaly_detection.py — Lightweight statistical anomaly detection for ExecutionOps.

Uses a transparent z-score based method on synthetic time-series data.
No external ML libraries required beyond NumPy.

DISCLAIMER: This module uses synthetic data generated for demonstration purposes.
Results do not represent real production detection performance.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

Z_SCORE_THRESHOLD = 2.5      # Flag points this many std devs from the mean
SEED = 42                    # For reproducible synthetic data
SYNTHETIC_DAYS = 30          # Days of synthetic history to generate


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class AnomalyPoint:
    """A single flagged anomaly in a metric time series."""
    timestamp: str
    metric: str
    value: float
    mean: float
    std: float
    z_score: float
    reason: str


@dataclass
class AnomalyReport:
    """Full anomaly detection result for a metric."""
    metric: str
    unit: str
    df: pd.DataFrame               # columns: timestamp, value, is_anomaly, z_score
    anomalies: List[AnomalyPoint]
    method: str = "Z-Score (threshold ±2.5σ)"
    disclaimer: str = (
        "Results are based on synthetic data generated for demonstration purposes. "
        "This does not represent production-grade anomaly detection."
    )


# ---------------------------------------------------------------------------
# Synthetic data generation
# ---------------------------------------------------------------------------

def _generate_metric_series(
    metric_name: str,
    base_value: float,
    noise_std: float,
    spike_indices: List[int],
    spike_multipliers: List[float],
    n_points: int,
    start: datetime,
    interval_minutes: int = 60,
) -> pd.DataFrame:
    """Generate a synthetic time series with controlled anomalies."""
    rng = np.random.default_rng(SEED + hash(metric_name) % 10000)
    values = rng.normal(base_value, noise_std, n_points)

    for idx, mult in zip(spike_indices, spike_multipliers):
        if 0 <= idx < n_points:
            values[idx] = base_value * mult

    timestamps = [
        (start + timedelta(minutes=i * interval_minutes)).isoformat()
        for i in range(n_points)
    ]

    return pd.DataFrame({"timestamp": timestamps, "value": values.clip(0)})


def generate_synthetic_metrics(days: int = SYNTHETIC_DAYS) -> dict[str, pd.DataFrame]:
    """
    Return a dict of metric_name → DataFrame(timestamp, value).
    The data is reproducible because of the fixed seed.
    """
    n_points = days * 24    # hourly
    start = datetime.utcnow() - timedelta(days=days)

    metrics = {
        "request_latency_ms": _generate_metric_series(
            "request_latency_ms", 220, 30,
            spike_indices=[120, 350, 480, 600],
            spike_multipliers=[6.0, 4.5, 8.0, 5.5],
            n_points=n_points, start=start,
        ),
        "http_error_rate_pct": _generate_metric_series(
            "http_error_rate_pct", 0.8, 0.4,
            spike_indices=[120, 350, 540],
            spike_multipliers=[25.0, 18.0, 30.0],
            n_points=n_points, start=start,
        ),
        "cpu_utilization_pct": _generate_metric_series(
            "cpu_utilization_pct", 45, 8,
            spike_indices=[200, 480],
            spike_multipliers=[2.0, 2.2],
            n_points=n_points, start=start,
        ),
        "memory_utilization_pct": _generate_metric_series(
            "memory_utilization_pct", 60, 5,
            spike_indices=[300, 600],
            spike_multipliers=[1.6, 1.7],
            n_points=n_points, start=start,
        ),
        "request_volume_rps": _generate_metric_series(
            "request_volume_rps", 500, 60,
            spike_indices=[350, 540],
            spike_multipliers=[3.5, 4.0],
            n_points=n_points, start=start,
        ),
    }
    return metrics


# ---------------------------------------------------------------------------
# Detection logic
# ---------------------------------------------------------------------------

def detect_anomalies(
    df: pd.DataFrame,
    metric_name: str,
    unit: str = "",
    threshold: float = Z_SCORE_THRESHOLD,
) -> AnomalyReport:
    """
    Apply z-score anomaly detection to a metric DataFrame.

    Parameters
    ----------
    df          : DataFrame with columns 'timestamp' and 'value'
    metric_name : Human-readable metric name
    unit        : Unit label (e.g., 'ms', '%')
    threshold   : Number of standard deviations to flag as anomalous

    Returns
    -------
    AnomalyReport with flagged points and explanation
    """
    values = df["value"].values
    mean = float(np.mean(values))
    std = float(np.std(values))

    z_scores = (values - mean) / std if std > 0 else np.zeros_like(values)
    is_anomaly = np.abs(z_scores) > threshold

    out_df = df.copy()
    out_df["z_score"] = z_scores
    out_df["is_anomaly"] = is_anomaly

    anomaly_points: List[AnomalyPoint] = []
    for i, flag in enumerate(is_anomaly):
        if flag:
            anomaly_points.append(
                AnomalyPoint(
                    timestamp=df["timestamp"].iloc[i],
                    metric=metric_name,
                    value=round(float(values[i]), 2),
                    mean=round(mean, 2),
                    std=round(std, 2),
                    z_score=round(float(z_scores[i]), 2),
                    reason=(
                        f"Value {values[i]:.2f}{unit} is {abs(z_scores[i]):.1f}σ "
                        f"from the mean ({mean:.2f}{unit}), "
                        f"exceeding the ±{threshold}σ threshold."
                    ),
                )
            )

    return AnomalyReport(
        metric=metric_name,
        unit=unit,
        df=out_df,
        anomalies=anomaly_points,
    )


METRIC_UNITS = {
    "request_latency_ms": "ms",
    "http_error_rate_pct": "%",
    "cpu_utilization_pct": "%",
    "memory_utilization_pct": "%",
    "request_volume_rps": " rps",
}

METRIC_LABELS = {
    "request_latency_ms": "Request Latency (ms)",
    "http_error_rate_pct": "HTTP Error Rate (%)",
    "cpu_utilization_pct": "CPU Utilization (%)",
    "memory_utilization_pct": "Memory Utilization (%)",
    "request_volume_rps": "Request Volume (rps)",
}


def run_all_anomaly_detection() -> dict[str, AnomalyReport]:
    """Generate synthetic data and detect anomalies for all metrics."""
    metrics_data = generate_synthetic_metrics()
    reports: dict[str, AnomalyReport] = {}
    for metric_name, df in metrics_data.items():
        unit = METRIC_UNITS.get(metric_name, "")
        reports[metric_name] = detect_anomalies(df, metric_name, unit)
    return reports
