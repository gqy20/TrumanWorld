import random
import socket

import httpx
import pytest

from scripts.town_api import paid_runs_blocked


@pytest.mark.parametrize("iteration", [1, 2])
def test_unit_random_sequence_restarts(iteration):
    assert random.random() == random.Random(42).random()


def test_nonlocal_network_is_blocked_before_resolution_or_connect():
    with pytest.raises(pytest.fail.Exception, match="External network disabled"):
        socket.getaddrinfo("provider.invalid", 443)
    with socket.socket() as client, pytest.raises(pytest.fail.Exception, match="External network"):
        client.connect_ex(("192.0.2.1", 443))
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(204))) as client:
        assert client.get("https://provider.invalid").status_code == 204


@pytest.mark.parametrize("flag", ["CI", "GITHUB_ACTIONS", "TRUMANWORLD_OFFLINE_TESTS"])
def test_live_opt_in_cannot_override_ci(monkeypatch, flag):
    for name in ("CI", "GITHUB_ACTIONS", "TRUMANWORLD_OFFLINE_TESTS"):
        monkeypatch.delenv(name, raising=False)
    assert not paid_runs_blocked()
    monkeypatch.setenv("TRUMANWORLD_RUN_LIVE_SDK_TESTS", "1")
    monkeypatch.setenv(flag, "true")
    assert paid_runs_blocked()
