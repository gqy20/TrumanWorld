"""Explicit paid replay only. Reserve the peak list price before each non-retried request."""

import json
import os
import httpx

MODEL = "deepseek/deepseek-v4.1-flash"
BASE = "https://api.commandcode.ai/provider"
LIMIT = 5_000_000_000  # nanodollars
MAX_OUTPUT = 768


class Decisions:
    def __init__(self, ledger, client):
        if (
            os.environ.get("TRUMANWORLD_LLM_MODEL") != MODEL
            or os.environ.get("TRUMANWORLD_LLM_BASE_URL", "").rstrip("/") != BASE
        ):
            raise ValueError("Unpriced model or endpoint")
        self.secret = os.environ["TRUMANWORLD_LLM_API_KEY"]
        self.client = client
        self.ledger = ledger
        self.reserved = (
            sum(json.loads(line).get("reserved", 0) for line in ledger.read_text().splitlines())
            if ledger.exists()
            else 0
        )

    def record(self, **fields):
        with self.ledger.open("a", encoding="utf8") as log:
            print(json.dumps(fields, ensure_ascii=False), file=log)

    async def __call__(self, tick, topic, role, facts, choices):
        question = f"你是小镇居民，角色与议题为{role}。根据公开数据{json.dumps(facts, ensure_ascii=False)}（金额分），权衡生活成本、经营及邻居意见。从{json.dumps(choices, ensure_ascii=False)}中选择一项。只输出对应英文键，无标点、解释或推理。"
        body = json.dumps(
            dict(
                model=MODEL,
                max_tokens=MAX_OUTPUT,
                stream=False,
                thinking={"type": "disabled"},
                messages=[dict(role="user", content=question)],
            ),
            ensure_ascii=False,
        ).encode()
        # https://commandcode.ai/models/deepseek-v4-1-flash, peak $0.30/$1.20 per million.
        reserve = (len(body) + 4096) * 300 + MAX_OUTPUT * 1200
        if self.reserved + reserve > LIMIT:
            self.record(tick=tick, topic=topic, status="budget")
            return None
        self.record(tick=tick, topic=topic, reserved=reserve, model=MODEL)
        self.reserved += reserve
        status = "transport"
        try:
            response = await self.client.post(
                BASE + "/v1/messages",
                content=body,
                headers={
                    "x-api-key": self.secret,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
            )
            status = response.status_code
            response.raise_for_status()
            data = response.json()
            usage = data["usage"]
            counts = [
                usage.get(k, 0)
                for k in (
                    "input_tokens",
                    "output_tokens",
                    "cache_read_input_tokens",
                    "cache_creation_input_tokens",
                )
            ]
            if any(type(n) is not int or n < 0 for n in counts):
                raise ValueError
            fresh, out, cached, written = counts
            answer = (
                "".join(i["text"] for i in data["content"] if i["type"] == "text")
                .strip()
                .strip('"')
            )
            choice = answer if answer in choices else None
            self.record(
                tick=tick,
                topic=topic,
                status=status,
                choice=choice,
                role=role,
                input=fresh,
                output=out,
                cached=cached,
                written=written,
                estimate=(fresh + written) * 150 + out * 600 + cached * 3,
            )
            return choice
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            self.record(tick=tick, topic=topic, status=status, choice=None)
            return None
