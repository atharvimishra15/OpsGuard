import json
import logging
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


class DockerRollbackManager:
    def __init__(
        self,
        container_name=None,
        network_name=None,
        app_port=None,
        stable_image_file=None,
        health_url=None,
        timeout=None,
        runner=None,
        session=None,
        logger=None,
    ):
        self.container_name = (
            container_name
            or os.getenv("OPSGUARD_CONTAINER_NAME", "opsguard-container")
        )
        self.network_name = (
            network_name
            or os.getenv("OPSGUARD_DOCKER_NETWORK", "opsguard-network")
        )
        self.app_port = int(os.getenv("OPSGUARD_APP_PORT", "5000")) if app_port is None else app_port
        self.stable_image_file = Path(
            stable_image_file
            or os.getenv(
                "OPSGUARD_STABLE_IMAGE_FILE",
                "deployment/.stable-image",
            )
        )
        self.health_url = (
            health_url
            or os.getenv("APP_HEALTH_URL", "http://localhost:5000/health")
        )
        self.timeout = timeout or float(os.getenv("HEALTH_CHECK_TIMEOUT_SECONDS", "5"))
        self.runner = runner or subprocess.run
        self.session = session or requests.Session()
        self.logger = logger or logging.getLogger("opsguard.rollback")

    def _log(self, status, **details):
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": status,
        }
        event.update(details)
        self.logger.info(json.dumps(event, default=str))

    def _docker(self, arguments, check=False):
        result = self.runner(
            ["docker", *arguments],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if check and result.returncode != 0:
            error = result.stderr.strip() or "Docker command failed"
            raise RuntimeError(error)
        return result

    def get_current_image(self):
        result = self._docker(
            ["inspect", "-f", "{{.Config.Image}}", self.container_name],
            check=True,
        )
        image = result.stdout.strip()
        if not image:
            raise RuntimeError("Docker returned an empty current image")
        return image

    def get_stable_image(self):
        if not self.stable_image_file.exists():
            return None
        image = self.stable_image_file.read_text(encoding="utf-8").strip()
        return image or None

    def prepare_deployment(self, new_image):
        current_image = self.get_current_image()
        stable_image = self.get_stable_image() or current_image
        self._log(
            "deployment_prepared",
            new_image=new_image,
            current_image=current_image,
            stable_image=stable_image,
        )
        return {
            "new_image": new_image,
            "current_image": current_image,
            "stable_image": stable_image,
        }

    def mark_stable_image(self, image):
        self.stable_image_file.parent.mkdir(parents=True, exist_ok=True)
        self.stable_image_file.write_text(image.strip() + "\n", encoding="utf-8")
        self._log("stable_image_recorded", image=image)

    def check_health(self, retries=None, delay_seconds=None):
        retries = retries if retries is not None else int(
            os.getenv("ROLLBACK_HEALTH_RETRIES", "10")
        )
        delay_seconds = delay_seconds if delay_seconds is not None else float(
            os.getenv("ROLLBACK_HEALTH_DELAY_SECONDS", "2")
        )

        for attempt in range(1, retries + 1):
            try:
                response = self.session.get(
                    self.health_url,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                payload = response.json()
                if payload.get("status") == "healthy":
                    self._log(
                        "health_check_passed",
                        attempt=attempt,
                        url=self.health_url,
                    )
                    return True
            except (requests.RequestException, ValueError) as error:
                self._log(
                    "health_check_failed",
                    attempt=attempt,
                    url=self.health_url,
                    error=str(error),
                )
            if attempt < retries:
                time.sleep(delay_seconds)

        self._log(
            "health_check_failed",
            attempt=retries,
            url=self.health_url,
            error="application did not become healthy",
        )
        return False

    def verify_deployment(self, image, retries=None, delay_seconds=None):
        healthy = self.check_health(retries=retries, delay_seconds=delay_seconds)
        if healthy:
            self.mark_stable_image(image)
            self._log("deployment_verified", image=image)
            return True
        self._log("deployment_failed", image=image)
        return False

    def rollback(self, stable_image=None, retries=None, delay_seconds=None):
        stable_image = stable_image or self.get_stable_image()
        if not stable_image:
            self._log("rollback_failed", reason="no_verified_stable_image")
            return {
                "success": False,
                "reason": "no_verified_stable_image",
                "stable_image": None,
            }

        try:
            current_image = self.get_current_image()
            if stable_image == current_image:
                self._log(
                    "rollback_skipped",
                    reason="stable_image_already_running",
                    stable_image=stable_image,
                )
                healthy = self.check_health(
                    retries=retries,
                    delay_seconds=delay_seconds,
                )
                return {
                    "success": healthy,
                    "reason": "stable_image_already_running",
                    "stable_image": stable_image,
                }

            self._log(
                "rollback_started",
                failed_image=current_image,
                stable_image=stable_image,
            )
            self._docker(["stop", self.container_name], check=True)
            self._docker(["rm", "-f", self.container_name], check=True)
            self._docker(
                [
                    "run",
                    "-d",
                    "--name",
                    self.container_name,
                    "--network",
                    self.network_name,
                    "-p",
                    f"{self.app_port}:5000",
                    stable_image,
                ],
                check=True,
            )
        except RuntimeError as error:
            self._log("rollback_failed", reason=str(error), stable_image=stable_image)
            return {
                "success": False,
                "reason": str(error),
                "stable_image": stable_image,
            }

        healthy = self.check_health(
            retries=retries,
            delay_seconds=delay_seconds,
        )
        if healthy:
            self.mark_stable_image(stable_image)
            self._log(
                "rollback_succeeded",
                stable_image=stable_image,
            )
            return {
                "success": True,
                "reason": "rollback_and_health_check_succeeded",
                "stable_image": stable_image,
            }

        self._log(
            "rollback_failed",
            reason="health_check_failed_after_restore",
            stable_image=stable_image,
        )
        return {
            "success": False,
            "reason": "health_check_failed_after_restore",
            "stable_image": stable_image,
        }


def main():
    import argparse

    parser = argparse.ArgumentParser(description="OpsGuard Docker deployment helper")
    parser.add_argument(
        "command",
        choices=["prepare", "verify", "rollback"],
    )
    parser.add_argument("image", nargs="?")
    arguments = parser.parse_args()

    manager = DockerRollbackManager()

    if arguments.command == "prepare":
        if not arguments.image:
            parser.error("prepare requires an image tag")
        report = manager.prepare_deployment(arguments.image)
    elif arguments.command == "verify":
        if not arguments.image:
            parser.error("verify requires an image tag")
        verified = manager.verify_deployment(arguments.image)
        report = {
            "success": verified,
            "image": arguments.image,
        }
    else:
        report = manager.rollback()

    print(json.dumps(report, indent=2, default=str))
    if arguments.command in ("rollback", "verify") and not report["success"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
