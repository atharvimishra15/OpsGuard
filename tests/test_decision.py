import logging
from unittest.mock import Mock

from ai.decision_engine import (
    DeploymentFailureDetector,
    RollbackDecisionEngine,
)


def test_isolated_anomaly_does_not_authorize_rollback():
    engine = RollbackDecisionEngine(
        required_anomaly_count=3,
        rollback_cooldown_seconds=600,
        logger=logging.getLogger("test.isolated"),
    )

    result = engine.evaluate(
        prediction=-1,
        app_healthy=False,
        container_available=True,
        stable_image="opsguard:v1",
    )

    assert result["authorized"] is False
    assert result["reason"] == "isolated_or_insufficient_anomaly_persistence"


def test_repeated_anomalies_require_health_failure():
    engine = RollbackDecisionEngine(
        required_anomaly_count=3,
        logger=logging.getLogger("test.repeated"),
    )

    first = engine.evaluate(-1, True, True, "opsguard:v1")
    second = engine.evaluate(-1, True, True, "opsguard:v1")
    third = engine.evaluate(-1, False, True, "opsguard:v1")

    assert first["authorized"] is False
    assert second["authorized"] is False
    assert third["authorized"] is True


def test_container_unavailable_supports_authorized_rollback():
    engine = RollbackDecisionEngine(
        required_anomaly_count=2,
        logger=logging.getLogger("test.container"),
    )

    engine.evaluate(-1, True, False, "opsguard:v1")
    result = engine.evaluate(-1, True, False, "opsguard:v1")

    assert result["authorized"] is True


def test_normal_prediction_clears_anomaly_persistence():
    engine = RollbackDecisionEngine(
        required_anomaly_count=2,
        logger=logging.getLogger("test.normal"),
    )

    engine.evaluate(-1, False, True, "opsguard:v1")
    engine.evaluate(1, True, True, "opsguard:v1")
    result = engine.evaluate(-1, False, True, "opsguard:v1")

    assert result["anomaly_count"] == 1
    assert result["authorized"] is False


def test_confirmed_deployment_failure_authorizes_verified_rollback():
    engine = RollbackDecisionEngine(
        required_anomaly_count=3,
        logger=logging.getLogger("test.deployment"),
    )

    result = engine.evaluate(
        prediction=1,
        app_healthy=False,
        container_available=True,
        stable_image="opsguard:v1",
        deployment_failed=True,
    )

    assert result["authorized"] is True
    assert result["reason"] == "confirmed_deployment_failure"


def test_missing_stable_image_never_authorizes():
    engine = RollbackDecisionEngine(
        required_anomaly_count=1,
        logger=logging.getLogger("test.no-target"),
    )

    result = engine.evaluate(
        prediction=-1,
        app_healthy=False,
        container_available=False,
        stable_image=None,
        deployment_failed=True,
    )

    assert result["authorized"] is False
    assert result["reason"] == "no_verified_stable_image"


def test_rollback_cooldown_prevents_repeat():
    engine = RollbackDecisionEngine(
        required_anomaly_count=1,
        rollback_cooldown_seconds=600,
        logger=logging.getLogger("test.cooldown"),
    )

    first = engine.evaluate(-1, False, True, "opsguard:v1")
    assert first["authorized"] is True
    engine.record_rollback()
    second = engine.evaluate(-1, False, True, "opsguard:v1")

    assert second["authorized"] is False
    assert second["reason"] == "rollback_cooldown_active"


def test_deployment_failure_detector_checks_health_and_container():
    session = Mock()
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {"status": "healthy"}
    session.get.return_value = response

    runner_result = Mock()
    runner_result.returncode = 0
    runner_result.stdout = "true"

    detector = DeploymentFailureDetector(
        health_url="http://app/health",
        container_name="opsguard-container",
        session=session,
        runner=Mock(return_value=runner_result),
    )

    assert detector.check_application_health() is True
    assert detector.check_container_availability() is True
    assert detector.detect_deployment_failure() is False
