"""Three surveyed lots on the bay map. Lengths are UE centimetres, money is cents."""

from dataclasses import dataclass
from app.sim.economic_state_service import (
    EconomicStateService,
    SYSTEM_EXTERNAL_ACCOUNT,
    agent_account,
)
from app.sim.town_civic import cafe_closed
from app.sim.world_map import SIDE_ACCESS_CM


@dataclass(frozen=True)
class Lot:
    title: str
    rights: str
    x: int
    y: int
    width: int
    depth: int
    frontage: int
    cost: int
    seats: int


LOTS = {
    "terrace": Lot("咖啡馆外摆", "公共用地 · 限时经营", 725, 175, 200, 200, 375, 1200, 2),
    "yard": Lot("住宅花园", "住户自用 · 自费", 625, -875, 125, 100, 325, 300, 0),
    "square": Lot("广场长椅与花坛", "公共用地 · 居民合资", -275, 425, 175, 150, 350, 600, 2),
}
CLOSED = {"removed", "rejected"}


def footprint(key, site, width):
    lot = LOTS[key]
    return dict(
        site=site,
        x=lot.x + (100 if site and key != "square" else 0),
        y=lot.y - (100 if site and key == "square" else 0),
        width=width,
        clearance=lot.frontage - width + (SIDE_ACCESS_CM if site and lot.seats else 0),
    )


def advice(ctx, key, actions):
    """Only accept public suggestions. The engine owns coordinates, money and votes."""
    proposals = ctx.state.get("space_advice")
    row = proposals.get(key) if isinstance(proposals, dict) else None
    if not isinstance(row, dict) or row.get("source") != "llm":
        return None
    site = row.get("site")
    reason = row.get("decision")
    action = row.get("action", "propose")
    if (
        type(site) is not int
        or site not in (0, 1)
        or not isinstance(reason, str)
        or not reason.strip()
        or len(reason) > 120
        or not reason.isprintable()
        or action not in actions
    ):
        return None
    proposals.pop(key)
    return site, reason.strip(), action


def placement_error(plan, projects):
    lot = LOTS[plan["id"]]
    x, y, w, d = (plan[k] for k in ("x", "y", "width", "depth"))
    if any(type(n) is not int or n % 25 for n in (x, y, w, d)) or w < lot.width or d != lot.depth:
        return "尺寸或网格不符"
    site = plan.get("site", 0)
    if type(site) is not int or site not in (0, 1):
        return "超出许可地块"
    allowed = footprint(plan["id"], site, w)
    if x != allowed["x"] or y != allowed["y"] or w > lot.width + 50:
        return "超出许可地块"
    if allowed["clearance"] < 150:
        return "通道不足 1.5 米"
    for other in projects:
        if other is plan or other["status"] in CLOSED:
            continue
        if (
            abs(x - other["x"]) * 2 < w + other["width"]
            and abs(y - other["y"]) * 2 < d + other["depth"]
        ):
            return "占地冲突"
    return ""


def change(ctx, p, state, reason, *, action=None, actor=None):
    p.update(status=state, reason=reason, changed=ctx.tick)
    ctx.emit(
        "town_project",
        project_id=p["id"],
        actor=actor or p["proposer_id"],
        location=p["location_id"],
        action=action or state,
        amount=p["paid"],
        target=p.get("worker_id") or None,
    )


def propose(ctx, key, place, person):
    lot = LOTS[key]
    projects = ctx.state["projects"]
    if any(p["id"] == key for p in projects):
        raise ValueError("Duplicate site")
    if person not in ctx.residents or place not in ctx.world.locations:
        raise ValueError("Unknown resident or site")
    if key == "yard" and (
        place != f"{ctx.run.id}-bachelor-apt"
        or not any(a.id == person and a.home_location_id == place for a in ctx.agents)
    ):
        raise ValueError("Not a resident of this property")
    if key == "terrace" and (
        place != ctx.business["location_id"] or ctx.world.agents[person].workplace_id != place
    ):
        raise ValueError("Not employed at this cafe")
    if key == "square" and ctx.world.locations[place].location_type != "plaza":
        raise ValueError("Not public square")
    suggestion = advice(ctx, key, ("propose",))
    visitors = [k for k in present(ctx, place) if ctx.world.agents[k].workplace_id != place]
    busy = len(visitors) > (lot.seats or 1)
    site = suggestion[0] if suggestion else int(busy)
    width = lot.width + (50 if key == "terrace" and not site else 0)
    p = dict(
        id=key,
        name=lot.title,
        location_id=place,
        rights=lot.rights,
        proposer_id=person,
        **footprint(key, site, width),
        depth=lot.depth,
        decision=suggestion[1]
        if suggestion
        else ("人多，选侧位避让" if busy else "选近位，方便使用"),
        source="llm" if suggestion else "heuristic",
        complaints=0,
        moves=0,
        cost=lot.cost,
        paid=0,
        labor=0,
        seats=lot.seats,
        users=[],
        visits=0,
        until=0,
        positions=[],
        support=0,
        oppose=0,
        abstain=0,
        worker_id="",
    )
    # Check the final footprint before reserving a lot. The initial wide proposal still needs review.
    if placement_error(dict(p, width=lot.width), projects):
        alternate = footprint(key, 1 - site, lot.width)
        if not placement_error({**p, **alternate}, projects):
            p.update(**alternate, decision="原址有占用，改选空位", source="heuristic")
    projects.append(p)
    change(
        ctx,
        p,
        "proposed",
        {
            "terrace": "客流增加，申请设置室外座位",
            "yard": "住户申请布置花箱和绿篱",
            "square": "多人到访，希望增加休息区",
        }[key],
    )
    return p


def ballot(ctx, p):
    cafe = p["id"] == "terrace"
    p.update(support=0, oppose=0, abstain=0, positions=[])
    for person, r in ctx.residents.items():
        a = ctx.world.agents.get(person)
        if p["clearance"] < 150:
            vote, why = "oppose", "保留行人通道"
        elif r["arrears"] or (cafe and ctx.business["arrears"]):
            vote, why = "oppose", "先解决欠薪"
        elif not cafe and r["cash"] < 2000:
            vote, why = "oppose", "无力分摊费用"
        elif cafe and a and a.workplace_id == p["location_id"]:
            vote, why = "support", "增加接待能力"
        elif cafe and r["cash"] < ctx.business["price"]:
            vote, why = "abstain", "暂无消费计划"
        elif cafe and person in ctx.state.get("cafe_buyers", []):
            vote, why = "support", "曾到店消费，需要座位"
        elif cafe and a and a.workplace_id:
            vote, why = "oppose", "担心上班绕路"
        else:
            vote, why = "support", "增加休息座位"
        p[vote] += 1
        p["positions"].append(dict(id=person, stance=vote, reason=why))


async def purchase(ctx, p, worker):
    cost = p["cost"]
    if p["paid"] or p["status"] != "approved" or placement_error(p, ctx.state["projects"]):
        raise ValueError("Invalid construction")
    shop = ctx.business
    if p["id"] == "terrace":
        if shop["balance"] < cost or shop["arrears"]:
            return False
        sources = {"business:" + shop["id"]: cost}
    else:
        people = (
            [p["proposer_id"]]
            if p["id"] == "yard"
            else sorted(v["id"] for v in p["positions"] if v["stance"] == "support")
        )
        if not people:
            return False
        amount, extra = divmod(cost, len(people))
        sources = {agent_account(k): amount + int(i < extra) for i, k in enumerate(people)}
        if any(ctx.residents[k]["cash"] < sources[agent_account(k)] + 1000 for k in people):
            return False
    service = EconomicStateService(ctx.session)

    async def pay(source, target, amount, reason):
        settled = await service.transfer_funds(
            run_id=ctx.run.id,
            tick_no=ctx.tick,
            from_account=source,
            to_account=target,
            amount_cents=amount,
            reason=reason,
            ref_id=p["id"],
            ref_type="project",
        )
        if settled != amount:
            raise RuntimeError("Incomplete project settlement")

    escrow = "project:" + p["id"]
    for account, amount in sources.items():
        await pay(account, escrow, amount, "project_funding")
        if account.startswith("agent:"):
            row = ctx.residents[account.removeprefix("agent:")]
            row["spent"] += amount
            row["cash"] -= amount
        else:
            shop["balance"] -= amount
            shop["costs"] += amount
    labor = cost // 5 if worker != p["proposer_id"] or p["id"] == "terrace" else 0
    await pay(escrow, SYSTEM_EXTERNAL_ACCOUNT, cost - labor, "project_materials")
    if labor:
        await pay(escrow, agent_account(worker), labor, "project_labor")
        ctx.residents[worker]["income"] += labor
        ctx.residents[worker]["cash"] += labor
    p.update(paid=cost, worker_id=worker, labor=labor)
    return True


def present(ctx, place):
    return sorted(
        a.id
        for a in ctx.world.agents.values()
        if a.location_id == place
        and not a.movement
        and a.id in ctx.residents
        and not (
            a.activity
            and (
                a.activity.claimed_resource_ids
                or a.activity.status in ("paused", "waiting_for_resource")
            )
        )
    )


def discover(ctx):
    existing = {p["id"] for p in ctx.state["projects"]}
    cafe = ctx.business["location_id"]
    if (
        "terrace" not in existing
        and ctx.business["sales"] - ctx.business.get("meal_sales", 0) >= 300
    ):
        staff = [k for k in present(ctx, cafe) if ctx.world.agents[k].workplace_id == cafe]
        if staff:
            propose(ctx, "terrace", cafe, staff[0])
    for site in ctx.world.locations.values():
        if site.location_type == "plaza" and "square" not in existing:
            visitors = present(ctx, site.id)
            if len(visitors) >= 2:
                propose(ctx, "square", site.id, visitors[0])
                existing.add("square")
        if site.id == f"{ctx.run.id}-bachelor-apt" and "yard" not in existing:
            at_home = present(ctx, site.id)
            owners = [
                a.id
                for a in ctx.agents
                if a.home_location_id == site.id
                and a.id in at_home
                and ctx.residents[a.id]["cash"] >= 3000
            ]
            if owners:
                propose(ctx, "yard", site.id, sorted(owners)[0])


def review_complaint(ctx, p, complainant):
    """Re-use the paid furniture. A new permit cannot be created by a model reply."""
    key = p["id"]
    others = [other for other in ctx.state["projects"] if other is not p]
    suggestion = advice(ctx, key, ("move", "remove", "keep"))
    site, reason, action = suggestion or (1, "侧移设施，腾出等候空间", "move")
    candidate = footprint(key, site, LOTS[key].width)
    if action == "move" and (
        candidate["clearance"] <= p["clearance"] or placement_error({**p, **candidate}, others)
    ):
        suggestion = None
        action = "keep"
    if action == "keep" and not suggestion:
        reason = "无更宽的可用位置，轮换座位"
    p.update(positions=[], support=0, oppose=0, abstain=0)
    for person, resident in ctx.residents.items():
        if action == "remove":
            agree = resident["arrears"] > 0 or person == complainant
            why = "整改负担过重" if agree else "仍需保留座位"
        elif action == "move":
            agree = not resident["arrears"] or person == complainant
            why = "移位让出通道" if agree else "优先处理欠薪"
        else:
            agree = person != complainant
            why = "轮换座位" if agree else "希望改善通行"
        stance = "support" if agree else "oppose"
        p[stance] += 1
        p["positions"].append(dict(id=person, stance=stance, reason=why))
    p.update(decision=reason, source="llm" if suggestion else "heuristic")
    if p["support"] * 2 <= len(ctx.residents):
        change(ctx, p, "active", "整改未过半，原址轮换座位", action="retained")
    elif action == "remove":
        p["users"] = []
        change(ctx, p, "removed", "投诉后表决撤除设施")
    elif action == "move":
        p.update(**candidate, moves=p.get("moves", 0) + 1)
        change(ctx, p, "active", "复议通过，移至侧位并轮换座位", action="moved")
    else:
        change(ctx, p, "active", "复议通过，原址轮换座位", action="retained")


def allocate(ctx, p):
    if not p["seats"]:
        return
    if p.get("_wait_tick") == ctx.tick:
        return
    claimant = p.pop("_petition", None)
    if claimant:
        review_complaint(ctx, p, claimant)
        if p["status"] == "removed":
            return
    people = present(ctx, p["location_id"])
    eligible = [k for k in people if ctx.world.agents[k].workplace_id != p["location_id"]]
    previous = p["users"]
    waiting = p.get("_waiting", [])
    # After a complaint, give waiting residents priority without counting continuing occupants twice.
    priority = waiting if p.get("complaints") else previous
    order = [k for k in priority if k in eligible] + [k for k in eligible if k not in priority]
    p["users"] = order[: p["seats"]]
    p["visits"] += len(set(p["users"]) - set(previous))
    denied = order[p["seats"] :]
    p["_waiting"] = denied
    if not denied:
        p.pop("_crowded", None)
    elif not p.get("_crowded"):
        repeated = next((k for k in denied if k in waiting), None)
        if repeated:
            p["_petition"] = repeated
            p["_crowded"] = True
            p["complaints"] = p.get("complaints", 0) + 1
            change(
                ctx, p, "active", "连续等候无座，申请调整布局", action="complaint", actor=repeated
            )
    p["_wait_tick"] = ctx.tick


async def advance(ctx):
    projects = ctx.state.get("projects")
    if projects is None:
        return
    for p in projects:
        status = p["status"]
        if status in CLOSED or p["changed"] >= ctx.tick:
            continue
        cafe = p["id"] == "terrace"
        if status in ("proposed", "revised"):
            error = placement_error(p, projects)
            if p["id"] != "yard":
                ballot(ctx, p)
            if cafe and status == "proposed" and error == "通道不足 1.5 米":
                p.update(**footprint("terrace", p.get("site", 0), LOTS["terrace"].width))
                change(ctx, p, "revised", "缩减占地，保留 1.75 米通道")
            elif error or (p["positions"] and p["support"] * 2 <= len(ctx.residents)):
                change(ctx, p, "rejected", error or "未获全体居民过半支持")
            else:
                change(
                    ctx,
                    p,
                    "approved",
                    "住户确认" if p["id"] == "yard" else "通过表决，等待现场施工",
                )
        elif status == "approved":
            candidates = present(ctx, p["location_id"])
            if p["positions"]:
                supporters = {v["id"] for v in p["positions"] if v["stance"] == "support"}
                candidates = [person for person in candidates if person in supporters]
            if cafe and (
                ctx.world.current_time.hour >= 21 or cafe_closed(ctx.world, p["location_id"])
            ):
                candidates = []
            if p["id"] == "yard":
                candidates = [k for k in candidates if k == p["proposer_id"]]
            if candidates:
                worker = next((k for k in candidates if k != p["proposer_id"]), candidates[0])
                if await purchase(ctx, p, worker):
                    change(ctx, p, "building", "已采购材料，现场布置中")
                else:
                    change(ctx, p, "rejected", "资金不足或有欠薪，未扣款")
            elif (ctx.tick - p["changed"]) * ctx.world.tick_minutes >= 1440:
                change(ctx, p, "rejected", "超过一天无人到场")
        else:
            if status == "building":
                if cafe:
                    p["until"] = (
                        ctx.tick + (4320 + ctx.world.tick_minutes - 1) // ctx.world.tick_minutes
                    )
                change(ctx, p, "active", "已完成布置")
            if cafe:
                if ctx.tick >= p["until"] and p["until"]:
                    if p["visits"] < 3 or ctx.business["arrears"]:
                        p["users"] = []
                        change(ctx, p, "removed", "试用结束，使用不足或欠薪，撤除外摆")
                        continue
                    p["until"] = 0
                    change(ctx, p, "active", "试用通过，保留外摆")
                closed = ctx.world.current_time.hour >= 21 or cafe_closed(
                    ctx.world, p["location_id"]
                )
                if closed and p["status"] == "active":
                    p["users"] = []
                    p.pop("_waiting", None)
                    p.pop("_crowded", None)
                    change(ctx, p, "stored", "闭店收起，次日复用")
                elif not closed and p["status"] == "stored":
                    change(ctx, p, "active", "营业恢复，重新摆放")
            if p["status"] == "active":
                allocate(ctx, p)
    discover(ctx)
