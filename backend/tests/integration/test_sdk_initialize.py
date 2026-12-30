"""Live diagnostic test for Claude SDK client initialization.

This isolates SDK/client startup from the full simulation tick flow so
`Control request timeout: initialize` can be reproduced directly.

Run locally with make backend-live-sdk-test AI_PAID=1.
"""

from __future__ import annotations

import asyncio
import os
import time

import pytest

from scripts.town_api import paid_runs_blocked

if paid_runs_blocked() or os.getenv("TRUMANWORLD_RUN_LIVE_SDK_TESTS") != "1":
    pytest.skip("Live SDK diagnostics require explicit local opt-in", allow_module_level=True)

pytest.importorskip("claude_agent_sdk")

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from app.cognition.claude.sdk_options import build_sdk_options
from app.infra.settings import get_settings


INITIALIZE_TIMEOUT_SECONDS = 20


def build_live_options() -> ClaudeAgentOptions:
    settings = get_settings()
    return build_sdk_options(
        settings,
        max_turns=1,
        max_budget_usd=0.05,
        model=settings.llm_model,
        cwd=str(settings.project_root),
        permission_mode="bypassPermissions",
    )


@pytest.mark.asyncio
@pytest.mark.integration
async def test_claude_sdk_client_initialize() -> None:
    settings = get_settings()
    client = ClaudeSDKClient(options=build_live_options())
    started_at = time.perf_counter()

    try:
        await asyncio.wait_for(client.connect(), timeout=INITIALIZE_TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - started_at
        pytest.fail(
            "Claude SDK initialize failed "
            f"after {elapsed:.2f}s with model={settings.llm_model!r}, "
            f"base_url={settings.llm_base_url!r}: {exc}"
        )
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass
