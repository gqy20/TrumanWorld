"""Exercise database command boundaries without a Docker daemon or a live database."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from subprocess import CalledProcessError
from unittest.mock import Mock

import pytest

spec = spec_from_file_location(
    "database_tasks", Path(__file__).resolve().parents[3] / "scripts/database_tasks.py"
)
tasks = module_from_spec(spec)
spec.loader.exec_module(tasks)
URL = "postgresql+psycopg://app:hide%40me@localhost:5432/"


@pytest.mark.parametrize(
    "target",
    [
        "",
        "invalid",
        "sqlite:///scratch_test",
        URL + "postgres",
        URL + "trumanworld",
        URL + "dev_test?dbname=live",
        URL + "my_test/extra",
    ],
)
def test_rejects_implicit_and_non_test_targets(target, monkeypatch):
    monkeypatch.delenv("TRUMANWORLD_TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv("TRUMANWORLD_DATABASE_URL", target)
    call = Mock()
    monkeypatch.setattr(tasks.subprocess, "run", call)
    with pytest.raises(SystemExit, match="_test") as exc:
        tasks.migrate(False)
    assert "hide" not in str(exc.value)
    call.assert_not_called()


@pytest.mark.parametrize("name", ["TRUMANWORLD_TEST_DATABASE_URL", "TRUMANWORLD_DATABASE_URL"])
def test_migration_uses_only_selected_test_database(name, monkeypatch):
    monkeypatch.delenv("TRUMANWORLD_TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv("TRUMANWORLD_DATABASE_URL", URL + "live")
    monkeypatch.setenv(name, URL + "trumanworld_test")
    call = Mock()
    monkeypatch.setattr(tasks.subprocess, "run", call)
    tasks.migrate(False)
    args = call.call_args
    assert args.args[0][-3:] == ["alembic", "upgrade", "head"]
    assert args.kwargs["cwd"].name == "backend" and args.kwargs["check"]
    env = args.kwargs["env"]
    assert env["PGPASSWORD"] == "hide@me"
    assert (
        env["TRUMANWORLD_DATABASE_URL"]
        == "postgresql+psycopg://app@localhost:5432/trumanworld_test"
    )
    assert "hide" not in str(args.args)


@pytest.fixture
def docker(monkeypatch):
    for key, value in dict(
        DB_CONTAINER_NAME="demo",
        DB_PORT="5440",
        POSTGRES_USER="app",
        POSTGRES_PASSWORD="private-marker",
        POSTGRES_DB="demo",
    ).items():
        monkeypatch.setenv(key, value)
    mock = Mock()
    monkeypatch.setattr(tasks, "docker", mock)
    return mock


def test_docker_exact_name_and_password_not_in_arguments(docker, capsys):
    docker.return_value = "demo-other running"
    tasks.container("start")
    args = docker.call_args.args
    assert args[0] == "run" and "127.0.0.1:5440:5432" in args
    assert "POSTGRES_PASSWORD" in args
    assert "private-marker" not in str(args) + capsys.readouterr().out
    docker.return_value = "demo exited"
    tasks.container("start")
    docker.assert_called_with("start", "demo")
    docker.return_value = "demo running"
    tasks.container("stop")
    docker.assert_called_with("stop", "demo")
    tasks.container("clean")
    docker.assert_called_with("rm", "-f", "demo")


def test_wait_retries_only_readiness_failures(docker, monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(tasks.time, "sleep", sleep)
    docker.side_effect = ["demo running", CalledProcessError(1, "pg_isready"), "ready"]
    tasks.container("wait")
    sleep.assert_called_once_with(2)
    docker.side_effect = ["demo exited"]
    with pytest.raises(SystemExit, match="not running"):
        tasks.container("wait")
