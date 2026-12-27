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
    for row in contracts:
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
    deal = _find(ctx.state["contracts"], contract_id)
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
    deal = _find(ctx.state["contracts"], contract_id)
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
            for d in ctx.state["contracts"]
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


async def advance(ctx: TownTick):
    """Residents volunteer from earned surplus and request help for a real cash-flow gap."""
    if ctx.state.get("mutual_tick", -1) >= ctx.tick:
        return
    ctx.state["mutual_tick"] = ctx.tick
    contracts = ctx.state["contracts"]
    groups = ctx.state["organizations"]
    for loan in contracts:
        borrower = loan["to_id"]
        if loan["status"] == "proposed":
            row = ctx.residents[borrower]
            accepts = (
                _need(row) > 0
                if loan["kind"] == "loan"
                else row["income"] - row["spent"] >= loan["amount"] and not row["arrears"]
            )
            await respond(ctx, loan["id"], borrower, accepts)
        elif loan["status"] in ("active", "breached") and ctx.tick >= loan["due"]:
            await settle(ctx, loan["id"], borrower)
    if groups or contracts or not ctx.residents:
        return
    people = sorted(ctx.residents)
    lender = max(
        people,
        key=lambda a: (
            ctx.residents[a]["income"] - ctx.residents[a]["spent"] - ctx.residents[a]["arrears"]
        ),
    )
    borrower = max(people, key=lambda a: _need(ctx.residents[a]))
    donor = ctx.residents[lender]
    surplus = min(donor["cash"], donor["income"] - donor["spent"])
    gap = _need(ctx.residents[borrower])
    if lender == borrower or surplus < 2 or gap <= 0 or donor["arrears"]:
        return
    group = found(ctx, lender)
    join(ctx, group["id"], borrower)
    contribution = min(surplus // 2, ctx.business["price"])
    await contribute(ctx, group["id"], lender, contribution)
    term = (30 + ctx.run.tick_minutes - 1) // ctx.run.tick_minutes
    propose(ctx, lender, borrower, min(gap, surplus - contribution), ctx.tick + max(2, term))
