
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai.data_collector import PrometheusDataCollector
from ai.model import AnomalyModel, FEATURE_COLUMNS


def configure_logging():
    logger = logging.getLogger("opsguard.ai")
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return logger

    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)

    log_directory = os.getenv("OPSGUARD_LOG_DIRECTORY", "logs")
    os.makedirs(log_directory, exist_ok=True)
    file_handler = logging.FileHandler(
        os.path.join(log_directory, "anomaly.log"),
        encoding="utf-8",
    )
    file_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(file_handler)
    return logger


def log_event(logger, status, **details):
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": status,
    }
    event.update(details)
    logger.info(json.dumps(event, default=str))


def detect_anomaly(
    collector=None,
    model=None,
    logger=None,
):
    collector = collector or PrometheusDataCollector()
    model = model or AnomalyModel()
    logger = logger or configure_logging()

    try:
        observations = collector.collect_historical()
    except Exception as error:
        log_event(
            logger,
            "monitoring_error",
            component="prometheus",
            error=str(error),
        )
        return {
            "status": "monitoring_error",
            "prediction": None,
            "mode": "demonstration",
            "error": str(error),
        }

    if observations.empty:
        log_event(
            logger,
            "insufficient_data",
            component="anomaly_detector",
            row_count=0,
            minimum_rows=model.minimum_training_rows,
        )
        return {
            "status": "insufficient_data",
            "prediction": None,
            "mode": "demonstration",
            "row_count": 0,
        }

    try:
        trained_rows = model.fit(observations)
    except ValueError as error:
        log_event(
            logger,
            "insufficient_data",
            component="anomaly_detector",
            row_count=len(observations),
            minimum_rows=model.minimum_training_rows,
            error=str(error),
        )
        return {
            "status": "insufficient_data",
            "prediction": None,
            "mode": "demonstration",
            "row_count": len(observations),
            "error": str(error),
        }

    latest = observations.iloc[-1]
    live_observation = {
        column: latest[column]
        for column in FEATURE_COLUMNS
    }
    prediction = model.predict(live_observation)
    result = {
        "status": "anomaly" if prediction == -1 else "normal",
        "prediction": prediction,
        "mode": "real_metrics",
        "row_count": trained_rows,
        "observation": live_observation,
    }
    log_event(
        logger,
        result["status"],
        component="anomaly_detector",
        prediction=prediction,
        mode=result["mode"],
        row_count=trained_rows,
        observation=live_observation,
    )
    return result


def get_metrics():
    collector = PrometheusDataCollector()
    observations = collector.collect_historical()
    if observations.empty:
        raise RuntimeError("No metrics found in Prometheus")
    return observations.iloc[-1]["request_rate"]


if __name__ == "__main__":
    report = detect_anomaly()
    print(json.dumps(report, indent=2, default=str))
