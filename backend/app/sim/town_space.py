"""Three surveyed lots on the bay map. Lengths are UE centimetres, money is cents."""

from dataclasses import dataclass
from app.sim.economic_state_service import (
    EconomicStateService,
    SYSTEM_EXTERNAL_ACCOUNT,
    agent_account,
)
from app.sim.town_civic import cafe_closed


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


def placement_error(plan, projects):
    lot = LOTS[plan["id"]]
    x, y, w, d = (plan[k] for k in ("x", "y", "width", "depth"))
    if any(type(n) is not int or n % 25 for n in (x, y, w, d)) or w < lot.width or d != lot.depth:
        return "尺寸或网格不符"
    if abs(x - lot.x) * 2 + w > lot.width + 50 or abs(y - lot.y) > 25:
        return "超出许可地块"
    if lot.frontage - w < 150:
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


def change(ctx, p, state, reason):
    p.update(status=state, reason=reason, changed=ctx.tick)
    ctx.emit(
        "town_project",
        project_id=p["id"],
        actor=p["proposer_id"],
        location=p["location_id"],
        action=state,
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
    width = lot.width + (50 if key == "terrace" else 0)
    p = dict(
        id=key,
        name=lot.title,
        location_id=place,
        rights=lot.rights,
        proposer_id=person,
        x=lot.x,
        y=lot.y,
        width=width,
        depth=lot.depth,
        clearance=lot.frontage - width,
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
    if "terrace" not in existing and ctx.business["sales"] >= 300:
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


def allocate(ctx, p):
    people = present(ctx, p["location_id"])
    eligible = [k for k in people if ctx.world.agents[k].workplace_id != p["location_id"]]
    previous = p["users"]
    p["users"] = sorted(eligible, key=lambda k: k not in previous)[: p["seats"]]
    p["visits"] += len(set(p["users"]) - set(previous))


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
            if cafe and status == "proposed" and error:
                p.update(width=LOTS["terrace"].width, clearance=175)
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
                    change(ctx, p, "stored", "闭店收起，次日复用")
                elif not closed and p["status"] == "stored":
                    change(ctx, p, "active", "营业恢复，重新摆放")
            if p["status"] == "active":
                allocate(ctx, p)
    discover(ctx)
