"""Resident deliberation on the first extension of cafe hours."""

from __future__ import annotations

from typing import TYPE_CHECKING
from app.sim.town_deliberation import VOTES

from app.scenario.runtime.fact_resolver import active_effect_location_ids

if TYPE_CHECKING:
    from app.sim.town import TownTick
    from app.sim.world import WorldState


def cafe_closed(world: WorldState, location_id: str | None) -> bool:
    shop = world.town_business
    if not shop or shop["location_id"] != location_id:
        return False
    return not (world.sleep_end_hour <= world.current_time.hour < shop["closing_hour"]) or any(
        location_id
        in active_effect_location_ids(world.current_tick, (world.world_effects or {}).get(key))
        for key in ("location_shutdowns", "power_outages")
    )


def _position(ctx, resident, hours, *, voting):
    shop = ctx.business
    agent = ctx.world.agents[resident["id"]]
    if (voting or agent.workplace_id == shop["location_id"]) and (
        shop["arrears"] or not shop["stock"]
    ):
        return "oppose", "先结清工资" if shop["arrears"] else "先补足库存"
    if agent.workplace_id == shop["location_id"]:
        if hours > 1:
            return "oppose", "保留晚间休息，最多加班一小时"
        return "support", "短班可以增加收入"
    if resident["cash"] < shop["price"]:
        return "abstain", "暂不考虑消费"
    if resident["id"] in ctx.state["cafe_buyers"] or agent.workplace_id:
        return "support", "延时方便下班后消费" if agent.workplace_id else "增加到店时段"
    return "abstain", "暂无晚间到店需求"


async def advance(ctx: TownTick):
    shop = ctx.business
    issues = ctx.state["issues"]
    if not issues:
        # Living costs also increase spent, so only settled sales identify cafe customers.
        buyers = ctx.state.setdefault("cafe_buyers", [])
        for event in ctx.events:
            if (
                event.event_type == "town_business"
                and event.payload.get("action") == "sale"
                and event.payload.get("business_id") == shop["id"]
                and event.actor_agent_id in ctx.residents
                and event.actor_agent_id not in buyers
            ):
                buyers.append(event.actor_agent_id)
        if not (shop["sales"] or shop["wages"] or shop["arrears"]):
            return
        customers = [
            row
            for row in ctx.residents.values()
            if ctx.world.agents[row["id"]].workplace_id != shop["location_id"]
            and (row["id"] in buyers or ctx.world.agents[row["id"]].workplace_id)
            and row["cash"] >= shop["price"]
        ]
        if not customers:
            return
        proposer = max(customers, key=lambda row: (row["id"] in buyers, row["id"]))["id"]
        issue = dict(
            id=f"{shop['id']}-hours",
            title="咖啡馆延长营业两小时",
            proposer_id=proposer,
            status="open",
            deadline=ctx.tick + 4,
            result="",
            positions=[],
        )
        issues.append(issue)
        ctx.state["extension_hours"] = 2
        action = "propose"
    else:
        issue = issues[-1]
        if issue["status"] in ("passed", "rejected"):
            return
        if issue["status"] == "open" and ctx.tick >= issue["deadline"] - 2:
            issue["status"] = "voting"
            action = "vote"
            proposal = ctx.state.get("negotiation")
            if proposal:
                if proposal["hours"] == 1:
                    ctx.state["extension_hours"] = 1
                    issue["title"] = "咖啡馆延长营业一小时"
                    action = "amend"
            elif any(
                p["stance"] == "oppose"
                and ctx.world.agents[p["id"]].workplace_id == shop["location_id"]
                for p in issue["positions"]
            ):
                ctx.state["extension_hours"] = 1
                issue["title"] = "咖啡馆延长营业一小时"
                action = "amend"
        elif issue["status"] == "voting" and ctx.tick >= issue["deadline"]:
            action = "resolve"
        else:
            return

    def emit(kind, actor=None, stance=None, source="heuristic"):
        ctx.emit(
            "town_issue",
            actor=actor,
            location=shop["location_id"],
            business_id=shop["id"],
            issue_id=issue["id"],
            status=issue["status"],
            action=kind,
            stance=stance,
            source=source,
        )

    if action != "resolve":
        negotiation = ctx.state.get("negotiation", {}) if issue["status"] == "voting" else {}
        emit(
            action,
            issue["proposer_id"] if action != "vote" else None,
            source="llm" if negotiation else "heuristic",
        )
        issue.update(support=0, oppose=0, abstain=0, positions=[])
        for resident in ctx.residents.values():
            stance, reason = _position(
                ctx, resident, ctx.state["extension_hours"], voting=issue["status"] == "voting"
            )
            vote = negotiation.get("votes", {}).get(resident["id"])
            source = "heuristic"
            if vote in VOTES and not shop["arrears"] and shop["stock"]:
                stance, reason, source = vote, VOTES[vote], "llm"
            issue[stance] += 1
            issue["positions"].append(dict(id=resident["id"], stance=stance, reason=reason))
            emit(
                "position" if issue["status"] == "open" else "ballot",
                resident["id"],
                stance,
                source,
            )
        if ctx.tick < issue["deadline"]:
            return

    if issue["support"] * 2 > len(issue["positions"]):
        shop["closing_hour"] += ctx.state["extension_hours"]
        issue["status"] = "passed"
        issue["result"] = f"通过，营业至 {shop['closing_hour']}:00"
    else:
        issue["status"] = "rejected"
        issue["result"] = "未获全体过半支持，维持原营业时间"
    emit("resolve")
