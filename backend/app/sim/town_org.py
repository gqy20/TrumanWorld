"""Voluntary mutual aid. Accepted obligations survive changes in group membership."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.sim.economic_state_service import EconomicStateService, agent_account

if TYPE_CHECKING:
    from app.sim.town import TownTick


def _find(rows, key):
    for row in rows:
        if row["id"] == key:
            return row
    raise ValueError("Unknown town record")


def _amount(value):
    if type(value) is not int or value <= 0:
        raise ValueError("Expected positive integer cents")


async def _cash(ctx, person):
    state = await EconomicStateService(ctx.session).econ_repo.get_for_agent(ctx.run.id, person)
    if state is None:
        raise ValueError("Missing resident account")
    return state.cash_cents


async def _pay(ctx, source, target, amount, reason, record):
    paid = await EconomicStateService(ctx.session).transfer_funds(
        run_id=ctx.run.id,
        tick_no=ctx.tick,
        from_account=source,
        to_account=target,
        amount_cents=amount,
        reason=reason,
        ref_id=record["id"],
        ref_type="contract" if "due" in record else "organization",
    )
    if paid != amount:
        raise RuntimeError("Incomplete settlement; roll back tick")


def _mutual_contracts(ctx):
    return (d for d in ctx.state["contracts"] if d["kind"] in ("loan", "cooperation"))


def propose(ctx: TownTick, sponsor, partner, amount, due, *, org_id=None):
    _amount(amount)
    if sponsor == partner or not {sponsor, partner} <= ctx.residents.keys():
        raise ValueError("Expected two distinct residents")
    if type(due) is not int or due <= ctx.tick:
        raise ValueError("Due tick must be in the future")
    kind = "loan" if org_id is None else "cooperation"
    if org_id is not None:
        members = _find(ctx.state["organizations"], org_id)["members"]
        _find(members, sponsor)
        _find(members, partner)
    contracts = ctx.state["contracts"]
    for row in _mutual_contracts(ctx):
        if row["to_id"] == partner and row["status"] in ("proposed", "active", "breached"):
            if (row["from_id"], row["amount"], row["due"]) == (sponsor, amount, due) and _group_id(
                ctx, row
            ) == org_id:
                return row
            raise ValueError("Partner has an outstanding contract")
    deal = dict(
        id=f"{kind}-{len(contracts) + 1}",
        kind=kind,
        from_id=sponsor,
        to_id=partner,
        amount=amount,
        due=due,
        status="proposed",
        compensation=0,
    )
    contracts.append(deal)
    if org_id is not None:
        ctx.state.setdefault("cooperations", {})[deal["id"]] = org_id
    # Lock the agreed fee before acceptance. compensation tracks money actually paid.
    penalty = (amount + 9) // 10
    ctx.state.setdefault("penalties", {})[deal["id"]] = penalty
    ctx.emit(
        "town_contract",
        actor=sponsor,
        target=partner,
        contract_id=deal["id"],
        action="proposed",
        organization_id=org_id,
        amount=amount,
        due=due,
        penalty=penalty,
    )
    return deal


def _group_id(ctx, deal):
    if deal["kind"] == "cooperation":
        return ctx.state["cooperations"][deal["id"]]
    return None


async def _perform(ctx, deal, payer, recipient, reason):
    # Cooperation means matching contributions, one at acceptance and one by the due date.
    org_id = _group_id(ctx, deal)
    if org_id is None:
        await _pay(
            ctx, agent_account(payer), agent_account(recipient), deal["amount"], reason, deal
        )
        return
    group = _find(ctx.state["organizations"], org_id)
    await _pay(
        ctx,
        agent_account(payer),
        "organization:" + org_id,
        deal["amount"],
        "cooperation_contribution",
        deal,
    )
    group["balance"] += deal["amount"]
    ctx.emit(
        "town_organization",
        actor=payer,
        organization_id=org_id,
        contract_id=deal["id"],
        action="contributed",
        amount=deal["amount"],
    )


async def respond(ctx: TownTick, contract_id, actor, accept):
    deal = _find(_mutual_contracts(ctx), contract_id)
    if actor != deal["to_id"] or type(accept) is not bool:
        raise ValueError("Only the partner can decide")
    if deal["status"] != "proposed":
        return
    sponsor = deal["from_id"]
    org_id = _group_id(ctx, deal)
    if org_id is not None:
        members = _find(ctx.state["organizations"], org_id)["members"]
        accept = accept and {actor, sponsor} <= {m["id"] for m in members}
    if accept and ctx.tick < deal["due"] and await _cash(ctx, sponsor) >= deal["amount"]:
        await _perform(ctx, deal, sponsor, actor, "loan_principal")
        deal["status"] = "active"
    else:
        deal["status"] = "rejected"
    ctx.emit(
        "town_contract", actor=actor, target=sponsor, contract_id=contract_id, action=deal["status"]
    )


async def settle(ctx: TownTick, contract_id, actor):
    deal = _find(_mutual_contracts(ctx), contract_id)
    if deal["to_id"] != actor:
        raise ValueError("Only the partner can repay")
    if deal["status"] not in ("active", "breached"):
        return
    sponsor = deal["from_id"]
    late = deal["status"] == "breached" or ctx.tick > deal["due"]
    fee = ctx.state["penalties"][contract_id] if late else 0
    if await _cash(ctx, actor) < deal["amount"] + fee:
        if deal["status"] == "breached" or ctx.tick < deal["due"]:
            return
        deal["status"] = "breached"
    else:
        accounts = (agent_account(actor), agent_account(sponsor))
        await _perform(ctx, deal, actor, sponsor, "loan_repayment")
        if late:
            await _pay(ctx, *accounts, fee, deal["kind"] + "_compensation", deal)
        deal.update(status="compensated" if late else "fulfilled", compensation=fee)
    ctx.emit(
        "town_contract",
        actor=actor,
        target=sponsor,
        contract_id=contract_id,
        action=deal["status"],
        compensation=deal["compensation"],
    )


def found(ctx: TownTick, actor):
    if actor not in ctx.residents:
        raise ValueError("Founder must be a resident")
    groups = ctx.state["organizations"]
    for group in groups:
        if any(m["id"] == actor for m in group["members"]):
            return group
    group = dict(
        id=f"mutual-{len(groups) + 1}",
        name="居民互助组",
        goal="短期周转",
        balance=0,
        members=[dict(id=actor, role="负责人")],
    )
    groups.append(group)
    ctx.emit("town_organization", actor=actor, organization_id=group["id"], action="founded")
    return group


def join(ctx: TownTick, org_id, actor):
    group = _find(ctx.state["organizations"], org_id)
    if actor not in ctx.residents or not group["members"]:
        raise ValueError("Expected a resident and open group")
    if any(m["id"] == actor for m in group["members"]):
        return
    group["members"].append(dict(id=actor, role="成员"))
    ctx.emit("town_organization", actor=actor, organization_id=org_id, action="joined")


def leave(ctx: TownTick, org_id, actor):
    group = _find(ctx.state["organizations"], org_id)
    members = group["members"]
    member = _find(members, actor)
    if len(members) == 1 and (
        group["balance"]
        or any(
            _group_id(ctx, d) == org_id and d["status"] in ("active", "breached")
            for d in _mutual_contracts(ctx)
        )
    ):
        raise ValueError("Settle group funds before closing")
    members.remove(member)
    if member["role"] == "负责人" and members:
        members[0]["role"] = "负责人"
        ctx.emit(
            "town_organization",
            actor=actor,
            target=members[0]["id"],
            organization_id=org_id,
            action="delegated",
        )
    ctx.emit("town_organization", actor=actor, organization_id=org_id, action="left")


async def contribute(ctx: TownTick, org_id, actor, amount):
    _amount(amount)
    group = _find(ctx.state["organizations"], org_id)
    _find(group["members"], actor)
    if await _cash(ctx, actor) < amount:
        raise ValueError("Insufficient contribution")
    await _pay(
        ctx, agent_account(actor), "organization:" + org_id, amount, "mutual_contribution", group
    )
    group["balance"] += amount
    ctx.emit(
        "town_organization",
        actor=actor,
        organization_id=org_id,
        action="contributed",
        amount=amount,
    )


async def grant(ctx: TownTick, org_id, actor, recipient, amount):
    _amount(amount)
    group = _find(ctx.state["organizations"], org_id)
    if _find(group["members"], actor)["role"] != "负责人" or actor == recipient:
        raise ValueError("Only the leader may fund another member")
    _find(group["members"], recipient)
    if group["balance"] < amount:
        raise ValueError("Insufficient group funds")
    await _pay(
        ctx, "organization:" + org_id, agent_account(recipient), amount, "mutual_grant", group
    )
    group["balance"] -= amount
    ctx.emit(
        "town_organization",
        actor=actor,
        target=recipient,
        organization_id=org_id,
        action="granted",
        amount=amount,
    )


def _need(row):
    return max(row["spent"] - row["income"], row["arrears"])


def _willing(ctx, person, other):
    profile = next(a for a in ctx.agents if a.id == person).personality or {}
    trust = ctx.world.relationship_contexts.get(person, {}).get(other, {}).get("trust", 0)
    return trust >= 0 and profile.get("agreeableness", 0.5) + trust >= 0.5


def _budget(ctx, person):
    row = ctx.residents[person]
    if row["arrears"]:
        return 0
    return max(0, min(row["cash"] - ctx.business["price"], row["income"] - row["spent"]))


async def _review(ctx, busy):
    groups = ctx.state["organizations"]
    group = next((g for g in groups if g["members"]), None)
    if group:
        leader = group["members"][0]["id"]
        for member in group["members"][1:]:
            actor = member["id"]
            if actor in busy:
                continue
            if not _willing(ctx, actor, leader) or not (
                _need(ctx.residents[actor]) or _budget(ctx, actor)
            ):
                leave(ctx, group["id"], actor)
                return
    # A settled gap or an unchanged surplus does not justify another request.
    reviewed = ctx.state.setdefault("mutual_review", {})
    people = sorted(ctx.residents.keys() - busy)
    donors = sorted((p for p in people if _budget(ctx, p) >= 2), key=lambda p: -_budget(ctx, p))
    gaps = {p: _need(ctx.residents[p]) - reviewed.get(p, {}).get("gap", 0) for p in people}
    applicants = sorted((p for p in people if gaps[p] > 0), key=lambda p: -gaps[p])
    savers = [p for p in donors if _budget(ctx, p) > reviewed.get(p, {}).get("budget", 0)]
    # Fund a single reserve per resident. A new loan can still proceed when it is full.
    reserve = ctx.business["price"] * len(ctx.residents) - (group["balance"] if group else 0)
    minutes = ctx.run.tick_minutes
    due = ctx.tick + max(2, (30 + minutes - 1) // minutes)
    for partners, sponsors, match in ((applicants, donors, False), (savers, savers, True)):
        if match and reserve < 2:
            continue
        pair = next(
            (
                (a, b)
                for a in sponsors
                for b in partners
                if a != b and (not group or _willing(ctx, a, leader)) and _willing(ctx, a, b)
            ),
            None,
        )
        if not pair:
            continue
        sponsor, partner = pair
        group = group or found(ctx, sponsor)
        key = group["id"]
        join(ctx, key, sponsor)
        for p in pair:
            reviewed[p] = dict(gap=_need(ctx.residents[p]), budget=_budget(ctx, p))
        if not _willing(ctx, partner, sponsor) or not _willing(
            ctx, partner, group["members"][0]["id"]
        ):
            ctx.emit(
                "town_organization",
                actor=partner,
                target=sponsor,
                organization_id=key,
                action="declined",
            )
            return
        join(ctx, key, partner)
        surplus = _budget(ctx, sponsor)
        if match:
            stake = min(
                surplus // 2, _budget(ctx, partner) // 2, ctx.business["price"], reserve // 2
            )
            propose(ctx, sponsor, partner, stake, due, org_id=key)
        else:
            donation = max(0, min(surplus // 2, ctx.business["price"], reserve))
            if donation:
                await contribute(ctx, key, sponsor, donation)
            propose(ctx, sponsor, partner, min(gaps[partner], surplus - donation), due)
        return


async def advance(ctx: TownTick):
    """Review voluntary participation every six simulated hours. Always honor existing debts."""
    if ctx.state.get("mutual_tick", -1) >= ctx.tick:
        return
    ctx.state["mutual_tick"] = ctx.tick
    busy = set(ctx.world.player_controls)
    for deal in _mutual_contracts(ctx):
        actor = deal["to_id"]
        if deal["status"] == "proposed":
            accepts = (
                _need(ctx.residents[actor]) > 0
                if deal["kind"] == "loan"
                else _budget(ctx, actor) >= deal["amount"]
            )
            await respond(ctx, deal["id"], actor, accepts and _willing(ctx, actor, deal["from_id"]))
            busy.update((actor, deal["from_id"]))
        elif deal["status"] in ("active", "breached"):
            if ctx.tick >= deal["due"]:
                await settle(ctx, deal["id"], actor)
            busy.add(actor)
            if deal["status"] != "breached":
                busy.add(deal["from_id"])
    if "controlled_group" in ctx.state or ctx.tick < ctx.state.get("mutual_next", 0):
        return
    minutes = ctx.run.tick_minutes
    await _review(ctx, busy)
    if ctx.state["organizations"]:
        ctx.state["mutual_next"] = ctx.tick + (360 + minutes - 1) // minutes
