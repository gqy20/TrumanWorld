"""Explicit paid replay only. Reserve the peak list price before each non-retried request."""

from asyncio import Lock, sleep
from datetime import UTC, datetime
from hashlib import sha256
import json
from time import perf_counter
import os
import httpx

MODEL = "deepseek/deepseek-v4.1-flash"
BASE = "https://api.commandcode.ai/provider"
LIMIT = 5_000_000_000  # nanodollars
MAX_OUTPUT = 768


def paid_runs_blocked():
    return any(
        os.getenv(key, "").lower() not in ("", "0", "false")
        for key in ("CI", "GITHUB_ACTIONS", "TRUMANWORLD_OFFLINE_TESTS")
    )


def require_local_run():
    if paid_runs_blocked():
        raise ValueError("Paid experiments are disabled in CI and offline tests")


class StudyBudget:
    """One durable account across seed processes. Unreported requests keep their full hold."""

    def __init__(self, db, ceiling):
        if type(ceiling) is not int or not 0 < ceiling <= 10_000_000_000:
            raise ValueError("Invalid study ceiling")
        self.db = db
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS budget (id INTEGER PRIMARY KEY, ceiling, used)")
            db.execute("CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, held, peak)")
            db.execute("INSERT OR IGNORE INTO budget VALUES (1, ?, 0)", (ceiling,))
            if db.execute("SELECT ceiling FROM budget WHERE id=1").fetchone()[0] != ceiling:
                raise ValueError("Study ceiling differs from the initial run")

    def hold(self, amount):
        if type(amount) is not int or amount <= 0:
            raise ValueError("Expected a positive reserve")
        with self.db as db:
            if not db.execute(
                "UPDATE budget SET used=used+? WHERE id=1 AND used+?<=ceiling", (amount, amount)
            ).rowcount:
                return None
            return db.execute("INSERT INTO requests(held) VALUES (?)", (amount,)).lastrowid

    def settle(self, request, peak):
        if type(peak) is not int or peak < 0:
            raise ValueError("Invalid usage charge")
        with self.db as db:
            row = db.execute(
                "UPDATE requests SET peak=? WHERE id=? AND peak IS NULL RETURNING held",
                (peak, request),
            ).fetchone()
            if row is None:
                raise RuntimeError("Unknown or already settled request")
            if peak > row[0]:
                db.execute("UPDATE budget SET used=used+ceiling WHERE id=1")
            else:
                db.execute("UPDATE budget SET used=used+? WHERE id=1", (peak - row[0],))
        if peak > row[0]:
            raise RuntimeError("Provider usage exceeded the reserved bound")


class Decisions:
    def __init__(self, ledger, client, *, config=None, limit=LIMIT, study=None):
        if type(limit) is not int or not 0 < limit <= LIMIT:
            raise ValueError("Trial budget must be positive and cannot exceed the shared ceiling")
        self.limit = limit
        self.study = study
        config = os.environ if config is None else config
        if (
            config.get("TRUMANWORLD_LLM_MODEL") != MODEL
            or config.get("TRUMANWORLD_LLM_BASE_URL", "").rstrip("/") != BASE
        ):
            raise ValueError("Unpriced model or endpoint")
        self.secret = config.get("TRUMANWORLD_LLM_API_KEY")
        if not self.secret or not self.secret.isascii() or not self.secret.isprintable():
            raise ValueError("Missing or invalid model key")
        self.failures = 0
        self.stopped = False
        self.recovery = Lock()
        self.client = client
        self.ledger = ledger
        self.reserved = (
            sum(
                json.loads(line).get("reserved", 0)
                for line in ledger.read_text(encoding="utf8").splitlines()
            )
            if ledger.exists()
            else 0
        )

    def record(self, **fields):
        with self.ledger.open("a", encoding="utf8") as log:
            print(json.dumps(fields, ensure_ascii=False), file=log)

    async def __call__(self, tick, topic, role, facts, choices):
        question = f"你是小镇居民，角色与议题为{role}。根据公开数据{json.dumps(facts, ensure_ascii=False)}（金额分），权衡生活成本、经营及邻居意见。从{json.dumps(choices, ensure_ascii=False)}中选择一项。只输出对应英文键，无标点、解释或推理。"
        return await self.complete(
            tick, topic, role, question, lambda text: text if text in choices else None
        )

    async def complete(self, tick, topic, role, question, parse):
        # Pause only batch studies. Probe with the next decision, never resend a paid request.
        if self.study and self.failures >= 3 and not self.stopped:
            async with self.recovery:
                if self.failures >= 3 and not self.stopped:
                    self.record(tick=tick, topic=topic, status="cooldown")
                    await sleep(240)
                    if self.failures >= 3 and not self.stopped:
                        answer = await self._send(tick, topic, role, question, parse)
                        if self.failures >= 3:
                            self.stopped = True
                        return answer
        if self.stopped or self.failures >= 3:
            self.record(tick=tick, topic=topic, status="circuit_open")
            return None
        return await self._send(tick, topic, role, question, parse)

    async def _send(self, tick, topic, role, question, parse):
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
        if self.study:
            request = self.study.hold(reserve)
            blocked = request is None
        else:
            blocked = self.reserved + reserve > self.limit
        if blocked:
            self.record(tick=tick, topic=topic, status="budget")
            return None
        now = datetime.now(UTC)
        receipt = {"request": request} if self.study else {}
        self.record(
            tick=tick, topic=topic, reserved=reserve, model=MODEL, utc=now.isoformat(), **receipt
        )
        self.reserved += reserve
        started = perf_counter()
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
            if not isinstance(usage, dict) or not {"input_tokens", "output_tokens"} <= usage.keys():
                raise ValueError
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
            peak = (fresh + written) * 300 + out * 1200 + cached * 6
            if self.study:
                self.study.settle(request, peak)
                provider_id = data.get("id") or response.headers.get("request-id")
                if isinstance(provider_id, str) and provider_id:
                    receipt["response_hash"] = sha256(provider_id.encode()).hexdigest()
            in_peak = now.weekday() < 5 and (1 <= now.hour < 4 or 6 <= now.hour < 10)
            try:
                answer = (
                    "".join(i["text"] for i in data["content"] if i["type"] == "text")
                    .strip()
                    .strip('"')
                )
                if answer.startswith("```json") and answer.endswith("```"):
                    answer = answer[7:-3].strip()
                choice = parse(answer)
            except (ValueError, KeyError, TypeError, AttributeError):
                choice = None
            self.failures = 0
            self.record(
                tick=tick,
                topic=topic,
                status=status,
                choice=choice
                if topic not in {"dialogue", "planner", "reflector", "reactor"}
                else None,
                accepted=choice is not None,
                action=getattr(choice, "action_type", None),
                latency_ms=round((perf_counter() - started) * 1000),
                role=role,
                input=fresh,
                output=out,
                cached=cached,
                written=written,
                estimate=peak if in_peak else peak // 2,
                peak=peak,
                **receipt,
            )
            return choice
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            self.failures += 1
            if isinstance(status, int) and 400 <= status < 500 and status != 408:
                self.stopped = True
            self.record(
                tick=tick,
                topic=topic,
                status=status,
                choice=None,
                error=type(exc).__name__,
                accepted=False,
                latency_ms=round((perf_counter() - started) * 1000),
                **receipt,
            )
            return None
