from pathlib import Path
from subprocess import run


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _dry_run(target: str) -> str:
    result = run(
        ["make", "--dry-run", target, "DB_PASSWORD=private-marker"],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def test_default_dev_uses_dotenv_database_without_starting_local_postgres():
    output = _dry_run("dev")

    assert "alembic upgrade head" in output
    assert "database_tasks.py" not in output
    assert "private-marker" not in output
    assert output.index("check-ports") < output.index("alembic") < output.index("dev-services")


def test_local_dev_is_the_explicit_container_database_workflow():
    output = _dry_run("local-dev")

    assert "alembic upgrade head" not in output
    assert "private-marker" not in output
    steps = [
        "check-ports",
        "database_tasks.py start",
        "database_tasks.py wait",
        "database_tasks.py local-migrate",
        "dev_services.py dev-services",
    ]
    positions = [output.index(step) for step in steps]
    assert positions == sorted(positions)
