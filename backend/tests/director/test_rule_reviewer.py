from __future__ import annotations

import pytest
from types import SimpleNamespace

from app.director import rule_reviewer
from app.director.rule_reviewer import DirectorRuleReviewer


class FakeModel:
    def __init__(self, content: str) -> None:
        self.content = content

    async def ainvoke(self, _prompt):
        return SimpleNamespace(content=self.content)


def _proposal():
    return SimpleNamespace(
        template_id="location_shutdown",
        parameters={"location_id": "cafe"},
        scope={},
        reason="temporary safety closure",
        risk_level="low",
        priority=10,
        requested_start_tick=1,
        requested_end_tick=10,
    )


@pytest.mark.asyncio
async def test_director_rule_reviewer_parses_structured_decision(monkeypatch):
    monkeypatch.setattr(
        rule_reviewer,
        "build_langgraph_chat_model",
        lambda _settings: FakeModel('{"decision":"approve","reason":"bounded"}'),
    )

    result = await DirectorRuleReviewer(object()).review(_proposal())

    assert result == {"decision": "approve", "reason": "bounded"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("not json", "fallback"),
        ('{"decision":"approve"}', "invalid reason"),
        ('{"decision":"maybe"}', "invalid decision"),
    ],
)
async def test_director_rule_reviewer_falls_back_on_invalid_response(
    monkeypatch, content, expected
):
    monkeypatch.setattr(
        rule_reviewer,
        "build_langgraph_chat_model",
        lambda _settings: FakeModel(content),
    )

    result = await DirectorRuleReviewer(object()).review(_proposal())

    assert result["decision"] == "reject"
    assert expected in result["reason"]


@pytest.mark.asyncio
async def test_unavailable_model_cannot_approve(monkeypatch):
    monkeypatch.setattr(rule_reviewer, "build_langgraph_chat_model", lambda _: None)
    assert (await DirectorRuleReviewer(object()).review(_proposal()))["decision"] == "reject"
