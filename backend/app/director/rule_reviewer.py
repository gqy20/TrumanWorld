"""LLM-backed reviewer for dynamic rule proposals.

The reviewer is advisory. Schema validation, lifecycle transitions and
activation remain deterministic in ``DynamicRuleService``.
"""

from __future__ import annotations

import json
from time import perf_counter
from typing import Any

from app.cognition.langgraph.model_factory import build_langgraph_chat_model
from app.infra.settings import Settings, get_settings
from app.infra.logging import get_logger

logger = get_logger(__name__)


class DirectorRuleReviewer:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        try:
            self._model = build_langgraph_chat_model(self.settings)
        except Exception:
            self._model = None

    async def review(self, proposal: Any) -> dict[str, str]:
        started_at = perf_counter()
        logger.info(
            "dynamic_rule_review_started",
            extra={
                "event": "dynamic_rule_review_started",
                "proposal_id": getattr(proposal, "id", None),
                "template_id": proposal.template_id,
                "risk_level": proposal.risk_level,
                "review_backend": "llm",
            },
        )
        if self._model is None:
            return self._fallback("director model unavailable", proposal, started_at)
        prompt = self._build_prompt(proposal)
        try:
            response = await self._model.ainvoke(prompt)
            content = response.content if hasattr(response, "content") else response
            if isinstance(content, list):
                content = "".join(
                    block.get("text", "") if isinstance(block, dict) else str(block)
                    for block in content
                )
            data = self._parse_json(str(content))
            decision = data.get("decision")
            if decision not in {"approve", "reject"}:
                return self._fallback("director returned an invalid decision", proposal, started_at)
            reason = data.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                return self._fallback("director returned an invalid reason", proposal, started_at)
            result = {"decision": decision, "reason": reason[:500]}
            logger.info(
                "dynamic_rule_review_completed",
                extra={
                    "event": "dynamic_rule_review_completed",
                    "proposal_id": getattr(proposal, "id", None),
                    "template_id": proposal.template_id,
                    "risk_level": proposal.risk_level,
                    "decision": decision,
                    "fallback": False,
                    "duration_ms": int((perf_counter() - started_at) * 1000),
                },
            )
            return result
        except Exception as exc:
            return self._fallback(
                f"director model fallback: {type(exc).__name__}", proposal, started_at
            )

    @staticmethod
    def _build_prompt(proposal: Any) -> str:
        payload = {
            "template_id": proposal.template_id,
            "parameters": proposal.parameters or {},
            "scope": proposal.scope or {},
            "reason": proposal.reason or "",
            "risk_level": proposal.risk_level,
            "priority": proposal.priority,
            "start_tick": proposal.requested_start_tick,
            "end_tick": proposal.requested_end_tick,
        }
        return (
            "你是世界模拟的导演审核器。请审核一条动态世界规则提案。\n"
            "只返回 JSON，不要 markdown。\n"
            '格式必须是 {"decision":"approve|reject","reason":"简短理由"}。\n'
            "提案内容：\n"
            f"{json.dumps(payload, ensure_ascii=False, sort_keys=True)}"
        )

    @staticmethod
    def _parse_json(content: str) -> dict[str, Any]:
        text = content.strip()
        if "```" in text:
            text = text.replace("```json", "").replace("```", "").strip()
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("director response is not an object")
        return data

    def _fallback(self, reason: str, proposal: Any, started_at: float) -> dict[str, str]:
        logger.warning(
            "dynamic_rule_review_fallback",
            extra={
                "event": "dynamic_rule_review_fallback",
                "proposal_id": getattr(proposal, "id", None),
                "template_id": getattr(proposal, "template_id", None),
                "fallback": True,
                "reason_code": reason,
                "duration_ms": int((perf_counter() - started_at) * 1000),
            },
        )
        return {"decision": "reject", "reason": reason}
