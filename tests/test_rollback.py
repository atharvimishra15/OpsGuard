import logging
from unittest.mock import Mock

import requests

from deployment.rollback_manager import DockerRollbackManager


def docker_result(stdout="", stderr="", returncode=0):
    result = Mock()
    result.stdout = stdout
    result.stderr = stderr
    result.returncode = returncode
    return result


def healthy_session():
    session = Mock()
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {"status": "healthy"}
    session.get.return_value = response
    return session


def test_prepare_deployment_preserves_current_and_stable_images(tmp_path):
    stable_file = tmp_path / ".stable-image"
    stable_file.write_text("opsguard:v1\n", encoding="utf-8")
    runner = Mock(return_value=docker_result(stdout="opsguard:v1\n"))
    manager = DockerRollbackManager(
        stable_image_file=stable_file,
        runner=runner,
        logger=logging.getLogger("test.prepare"),
    )

    report = manager.prepare_deployment("opsguard:v2")

    assert report["current_image"] == "opsguard:v1"
    assert report["stable_image"] == "opsguard:v1"
    assert stable_file.read_text(encoding="utf-8").strip() == "opsguard:v1"


def test_rollback_restores_stable_image_and_verifies_health(tmp_path):
    stable_file = tmp_path / ".stable-image"
    stable_file.write_text("opsguard:v1\n", encoding="utf-8")
    runner = Mock(
        side_effect=[
            docker_result(stdout="opsguard:v2\n"),
            docker_result(),
            docker_result(),
            docker_result(),
        ]
    )
    manager = DockerRollbackManager(
        stable_image_file=stable_file,
        runner=runner,
        session=healthy_session(),
        logger=logging.getLogger("test.rollback"),
    )

    report = manager.rollback(retries=1, delay_seconds=0)

    assert report["success"] is True
    assert report["stable_image"] == "opsguard:v1"
    commands = [call.args[0] for call in runner.call_args_list]
    assert commands[1][:2] == ["docker", "stop"]
    assert commands[2][:3] == ["docker", "rm", "-f"]
    assert "opsguard:v1" in commands[3]


def test_rollback_refuses_when_no_stable_image_exists(tmp_path):
    manager = DockerRollbackManager(
        stable_image_file=tmp_path / ".missing-stable-image",
        runner=Mock(),
        logger=logging.getLogger("test.no-target"),
    )

    report = manager.rollback()

    assert report["success"] is False
    assert report["reason"] == "no_verified_stable_image"


def test_failed_post_rollback_health_is_reported(tmp_path):
    stable_file = tmp_path / ".stable-image"
    stable_file.write_text("opsguard:v1\n", encoding="utf-8")
    runner = Mock(
        side_effect=[
            docker_result(stdout="opsguard:v2\n"),
            docker_result(),
            docker_result(),
            docker_result(),
        ]
    )
    unhealthy = Mock()
    response = Mock()
    response.raise_for_status.side_effect = requests.ConnectionError("offline")
    unhealthy.get.return_value = response

    manager = DockerRollbackManager(
        stable_image_file=stable_file,
        runner=runner,
        session=unhealthy,
        logger=logging.getLogger("test.rollback-health"),
    )

    report = manager.rollback(retries=1, delay_seconds=0)

    assert report["success"] is False
    assert report["reason"] == "health_check_failed_after_restore"


def test_verify_deployment_marks_only_healthy_image_stable(tmp_path):
    stable_file = tmp_path / ".stable-image"
    manager = DockerRollbackManager(
        stable_image_file=stable_file,
        session=healthy_session(),
        runner=Mock(),
        logger=logging.getLogger("test.verify"),
    )

    assert manager.verify_deployment(
        "opsguard:v2",
        retries=1,
        delay_seconds=0,
    ) is True
    assert stable_file.read_text(encoding="utf-8").strip() == "opsguard:v2"
