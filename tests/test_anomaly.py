import logging
from unittest.mock import Mock

import pandas as pd
import pytest
import requests

from ai.anomaly_detector import detect_anomaly
from ai.data_collector import PrometheusDataCollector
from ai.model import AnomalyModel


def fake_response(payload, status_code=200):
    response = Mock()
    response.raise_for_status.return_value = None
    response.status_code = status_code
    response.json.return_value = payload
    return response


def test_collector_merges_range_metrics_and_request_rate():
    session = Mock()
    response_payload = {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "values": [
                        [1700000000, "1.25"],
                        [1700000015, "invalid"],
                        [1700000030, "2.50"],
                    ]
                }
            ],
        },
    }
    session.get.return_value = fake_response(response_payload)

    collector = PrometheusDataCollector(
        prometheus_url="http://prometheus:9090",
        session=session,
    )

    frame = collector._series_frame(
        response_payload["data"]["result"],
        "request_rate",
    )

    assert list(frame.columns) == ["request_rate"]
    assert frame["request_rate"].tolist() == [1.25, 2.5]


def test_collector_handles_invalid_prometheus_response():
    session = Mock()
    session.get.return_value = fake_response({
        "status": "error",
        "error": "bad query",
    })
    collector = PrometheusDataCollector(session=session)

    with pytest.raises(RuntimeError, match="unsuccessful status"):
        collector.range_query("up")


def test_collector_handles_connection_error():
    session = Mock()
    session.get.side_effect = requests.ConnectionError("offline")
    collector = PrometheusDataCollector(session=session)

    with pytest.raises(RuntimeError, match="Prometheus range query failed"):
        collector.range_query("up")


def test_model_predicts_normal_and_anomalous_observations():
    rows = []
    for index in range(100):
        rows.append({
            "request_rate": 10 + (index % 3),
            "app_health": 1,
            "container_cpu": 0.2 + (index % 5) * 0.001,
            "container_memory": 100_000_000 + (index % 10) * 100,
        })
    observations = pd.DataFrame(rows)
    model = AnomalyModel(
        contamination=0.1,
        random_state=42,
        minimum_training_rows=20,
    )
    model.fit(observations)

    normal = model.predict({
        "request_rate": 11,
        "app_health": 1,
        "container_cpu": 0.2,
        "container_memory": 100_000_100,
    })
    anomalous = model.predict({
        "request_rate": 1000,
        "app_health": 0,
        "container_cpu": 50,
        "container_memory": 10_000_000_000,
    })

    assert normal in (-1, 1)
    assert anomalous == -1


def test_model_rejects_insufficient_real_data():
    observations = pd.DataFrame([
        {
            "request_rate": 1,
            "app_health": 1,
            "container_cpu": 0.1,
            "container_memory": 100,
        }
        for _ in range(5)
    ])
    model = AnomalyModel(minimum_training_rows=20)

    with pytest.raises(ValueError, match="Insufficient real historical data"):
        model.fit(observations)


def test_model_rejects_missing_feature():
    model = AnomalyModel(minimum_training_rows=2)

    with pytest.raises(ValueError, match="Missing feature columns"):
        model.fit(pd.DataFrame({"request_rate": [1, 2]}))


def test_detector_reports_demonstration_mode_for_missing_data():
    collector = Mock()
    collector.collect_historical.return_value = pd.DataFrame()
    model = AnomalyModel(minimum_training_rows=20)
    logger = logging.getLogger("test.detector.empty")
    logger.handlers = []
    logger.propagate = False

    report = detect_anomaly(
        collector=collector,
        model=model,
        logger=logger,
    )

    assert report["mode"] == "demonstration"
    assert report["prediction"] is None
    assert report["status"] == "insufficient_data"


def test_detector_reports_real_metrics_prediction():
    observations = pd.DataFrame([
        {
            "request_rate": 10 + (index % 3),
            "app_health": 1,
            "container_cpu": 0.2 + (index % 2) * 0.01,
            "container_memory": 100_000_000 + index,
        }
        for index in range(30)
    ])
    collector = Mock()
    collector.collect_historical.return_value = observations
    model = AnomalyModel(
        contamination=0.1,
        random_state=42,
        minimum_training_rows=20,
    )
    logger = logging.getLogger("test.detector.real")
    logger.handlers = []
    logger.propagate = False

    report = detect_anomaly(
        collector=collector,
        model=model,
        logger=logger,
    )

    assert report["mode"] == "real_metrics"
    assert report["prediction"] in (-1, 1)
    assert report["row_count"] == 30
