"""LLM-backed reviewer for dynamic rule proposals.

The reviewer is advisory. Schema validation, lifecycle transitions and
activation remain deterministic in ``DynamicRuleService``.
"""

from __future__ import annotations

import json
from typing import Any

from app.cognition.langgraph.model_factory import build_langgraph_chat_model
from app.infra.settings import Settings, get_settings


class DirectorRuleReviewer:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._model = build_langgraph_chat_model(self.settings)

    async def review(self, proposal: Any) -> dict[str, str]:
        if self._model is None:
            return self._fallback("director model unavailable")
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
                return self._fallback("director returned an invalid decision")
            reason = data.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                reason = "director model decision"
            return {"decision": decision, "reason": reason[:500]}
        except Exception as exc:
            return self._fallback(f"director model fallback: {type(exc).__name__}")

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

    @staticmethod
    def _fallback(reason: str) -> dict[str, str]:
        return {"decision": "approve", "reason": reason}
