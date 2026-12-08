import json
import logging
import os
import subprocess
from datetime import datetime, timezone

import requests


class DeploymentFailureDetector:
    def __init__(
        self,
        health_url=None,
        container_name=None,
        timeout=None,
        session=None,
        runner=None,
    ):
        self.health_url = (
            health_url
            or os.getenv("APP_HEALTH_URL", "http://localhost:5000/health")
        )
        self.container_name = (
            container_name
            or os.getenv("OPSGUARD_CONTAINER_NAME", "opsguard-container")
        )
        self.timeout = timeout or float(os.getenv("HEALTH_CHECK_TIMEOUT_SECONDS", "5"))
        self.session = session or requests.Session()
        self.runner = runner or subprocess.run

    def check_application_health(self):
        try:
            response = self.session.get(
                self.health_url,
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
            return payload.get("status") == "healthy"
        except (requests.RequestException, ValueError):
            return False

    def check_container_availability(self):
        try:
            result = self.runner(
                [
                    "docker",
                    "inspect",
                    "-f",
                    "{{.State.Running}}",
                    self.container_name,
                ],
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            return result.returncode == 0 and result.stdout.strip().lower() == "true"
        except (OSError, subprocess.SubprocessError):
            return False

    def detect_deployment_failure(
        self,
        deployment_health_passed=None,
        container_available=None,
    ):
        if deployment_health_passed is None:
            deployment_health_passed = self.check_application_health()
        if container_available is None:
            container_available = self.check_container_availability()
        return not deployment_health_passed or not container_available


class RollbackDecisionEngine:
    def __init__(
        self,
        required_anomaly_count=None,
        anomaly_window_seconds=None,
        rollback_cooldown_seconds=None,
        logger=None,
    ):
        self.required_anomaly_count = (
            required_anomaly_count
            if required_anomaly_count is not None
            else int(os.getenv("ANOMALY_REQUIRED_COUNT", "3"))
        )
        self.anomaly_window_seconds = (
            anomaly_window_seconds
            if anomaly_window_seconds is not None
            else int(os.getenv("ANOMALY_WINDOW_SECONDS", "300"))
        )
        self.rollback_cooldown_seconds = (
            rollback_cooldown_seconds
            if rollback_cooldown_seconds is not None
            else int(os.getenv("ROLLBACK_COOLDOWN_SECONDS", "600"))
        )
        self.anomaly_timestamps = []
        self.last_rollback_timestamp = None
        self.logger = logger or logging.getLogger("opsguard.decision")

    @staticmethod
    def _now():
        return datetime.now(timezone.utc)

    def _log(self, decision, reason, **details):
        event = {
            "timestamp": self._now().isoformat(),
            "status": decision,
            "reason": reason,
        }
        event.update(details)
        self.logger.info(json.dumps(event, default=str))

    def evaluate(
        self,
        prediction,
        app_healthy,
        container_available,
        stable_image=None,
        deployment_failed=False,
    ):
        now = self._now()

        if prediction == -1:
            self.anomaly_timestamps.append(now)
        else:
            self.anomaly_timestamps = []

        cutoff = now.timestamp() - self.anomaly_window_seconds
        self.anomaly_timestamps = [
            timestamp
            for timestamp in self.anomaly_timestamps
            if timestamp.timestamp() >= cutoff
        ]
        repeated_anomalies = (
            len(self.anomaly_timestamps) >= self.required_anomaly_count
        )

        if not stable_image:
            result = "deny"
            reason = "no_verified_stable_image"
        elif (
            self.last_rollback_timestamp is not None
            and now.timestamp() - self.last_rollback_timestamp.timestamp()
            < self.rollback_cooldown_seconds
        ):
            result = "deny"
            reason = "rollback_cooldown_active"
        elif deployment_failed:
            result = "authorize"
            reason = "confirmed_deployment_failure"
        elif repeated_anomalies and (not app_healthy or not container_available):
            result = "authorize"
            reason = "repeated_anomalies_with_unhealthy_application"
        elif prediction == -1 and not repeated_anomalies:
            result = "deny"
            reason = "isolated_or_insufficient_anomaly_persistence"
        else:
            result = "deny"
            reason = "safety_conditions_not_met"

        self._log(
            result,
            reason,
            prediction=prediction,
            anomaly_count=len(self.anomaly_timestamps),
            app_healthy=app_healthy,
            container_available=container_available,
            deployment_failed=deployment_failed,
            stable_image=stable_image,
        )

        return {
            "decision": result,
            "reason": reason,
            "anomaly_count": len(self.anomaly_timestamps),
            "authorized": result == "authorize",
        }

    def record_rollback(self, timestamp=None):
        self.last_rollback_timestamp = timestamp or self._now()
