"""Offline demonstration inputs only. Invoke after the regular town tick on a fresh run."""

from app.sim import town_org as org


async def control(ctx):
    if ctx.state.get("control_tick", 0) >= ctx.tick:
        return
    ctx.state["control_tick"] = ctx.tick
    if ctx.tick == 1:
        busy = {
            p
            for row in ctx.state["contracts"]
            if row["kind"] != "employment"
            for p in (row["from_id"], row["to_id"])
        }
        available = sorted(ctx.residents.keys() - busy)
        if len(available) < 3:
            raise ValueError("Controlled town needs three free residents")
        leader, borrower, partner = available[:3]
        key = org.found(ctx, leader)["id"]
        org.join(ctx, key, partner)
        org.join(ctx, key, borrower)
        loan = org.propose(ctx, leader, borrower, 2000, 4)
        match = org.propose(ctx, leader, partner, 150, 3, org_id=key)
        await org.respond(ctx, loan["id"], borrower, True)
        await org.respond(ctx, match["id"], partner, True)
        ctx.state["controlled_group"] = (key, leader, borrower)
    elif ctx.tick in (3, 4):
        key, leader, borrower = ctx.state["controlled_group"]
        if ctx.tick == 3:
            await org.contribute(ctx, key, borrower, await org._cash(ctx, borrower))
            org.leave(ctx, key, borrower)
        else:
            org.join(ctx, key, borrower)
            await org.grant(ctx, key, leader, borrower, 3000)
