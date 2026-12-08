import os
import time
from datetime import datetime, timezone

import pandas as pd
import requests


class PrometheusDataCollector:
    def __init__(self, prometheus_url=None, session=None, timeout=None):
        self.prometheus_url = (
            prometheus_url
            or os.getenv("PROMETHEUS_URL", "http://localhost:9090")
        ).rstrip("/")
        self.session = session or requests.Session()
        self.timeout = timeout or float(os.getenv("PROMETHEUS_TIMEOUT_SECONDS", "10"))

    def range_query(self, query, start=None, end=None, step=None):
        end = end or datetime.now(timezone.utc)
        start = start or (end.timestamp() - int(
            os.getenv("PROMETHEUS_HISTORY_SECONDS", "3600")
        ))
        step = step or os.getenv("PROMETHEUS_QUERY_STEP", "15s")

        if hasattr(start, "timestamp"):
            start_value = start.timestamp()
        else:
            start_value = float(start)
        if hasattr(end, "timestamp"):
            end_value = end.timestamp()
        else:
            end_value = float(end)

        try:
            response = self.session.get(
                f"{self.prometheus_url}/api/v1/query_range",
                params={
                    "query": query,
                    "start": start_value,
                    "end": end_value,
                    "step": step,
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as error:
            raise RuntimeError(f"Prometheus range query failed: {error}") from error

        if payload.get("status") != "success":
            raise RuntimeError(
                "Prometheus range query returned an unsuccessful status"
            )

        data = payload.get("data") or {}
        if data.get("resultType") != "matrix":
            raise RuntimeError("Invalid Prometheus response: expected matrix data")
        return data.get("result") or []

    @staticmethod
    def _series_frame(result, column_name):
        frames = []
        for series in result:
            values = []
            timestamps = []
            for timestamp, raw_value in series.get("values", []):
                try:
                    value = float(raw_value)
                except (TypeError, ValueError):
                    continue
                if pd.notna(value):
                    timestamps.append(pd.to_datetime(float(timestamp), unit="s", utc=True))
                    values.append(value)
            if timestamps:
                frames.append(
                    pd.DataFrame(
                        {column_name: values},
                        index=pd.DatetimeIndex(timestamps),
                    )
                )

        if not frames:
            return pd.DataFrame(columns=[column_name])

        combined = pd.concat(frames)
        combined.index = combined.index.floor("15s")
        combined = combined[~combined.index.duplicated(keep="last")]
        return combined.sort_index()

    def collect_historical(self):
        queries = {
            "request_rate": "sum(rate(opsguard_requests_total[5m]))",
            "app_health": "opsguard_app_status",
            "container_cpu": (
                'sum(rate(container_cpu_usage_seconds_total'
                '{name="opsguard-container"}[5m]))'
            ),
            "container_memory": (
                'sum(container_memory_usage_bytes'
                '{name="opsguard-container"})'
            ),
        }
        fallbacks = {
            "container_cpu": 'sum(rate(container_cpu_usage_seconds_total{id="/"}[5m]))',
            "container_memory": 'sum(container_memory_usage_bytes{id="/"})',
        }

        frames = []
        for column_name, query in queries.items():
            try:
                result = self.range_query(query)
            except RuntimeError:
                result = []
            if not result and column_name in fallbacks:
                try:
                    result = self.range_query(fallbacks[column_name])
                except RuntimeError:
                    result = []
            frame = self._series_frame(result, column_name)
            if not frame.empty:
                frames.append(frame)

        if not frames:
            return pd.DataFrame(
                columns=["request_rate", "app_health", "container_cpu", "container_memory"]
            )

        dataset = pd.concat(frames, axis=1, join="inner")
        dataset = dataset.replace([float("inf"), float("-inf")], pd.NA).dropna()
        dataset.index.name = "timestamp"
        return dataset
