"""Employer cash flow and activity-backed sales, inside the simulation tick transaction."""

from app.sim.economic_state_service import (
    REASON_SEED_CAPITAL,
    REASON_WORK_INCOME,
    SYSTEM_EXTERNAL_ACCOUNT,
    EconomicStateService,
    agent_account,
)
from app.sim.town import employment
from app.sim.town_civic import cafe_closed

OFFICE_SERVICE_PER_MINUTE = 10


def purchase_error(world, agent_id, activity_type, location_id):
    business = world.town_business
    if not business or activity_type != "drink_coffee" or location_id != business["location_id"]:
        return None
    active = sum(
        1
        for person in world.agents.values()
        if person.activity is not None
        and person.activity.is_active
        and person.activity.activity_type == "drink_coffee"
        and (person.activity.target_entity_id or person.location_id) == location_id
    )
    if business["stock"] <= active:
        return "cafe_out_of_stock"
    if world.economic_balances.get(agent_id, 0) < business["price"]:
        return "cafe_insufficient_cash"
    return None


async def advance(ctx):
    businesses = ctx.state["businesses"]
    for business in businesses:
        await _settle(ctx, business)
    for owner, resident in ctx.residents.items():
        resident["arrears"] = sum(b["wage_debts"].get(owner, 0) for b in businesses)


async def settle_meals(ctx, paid):
    """Clear the staffed shift's meal share from living expenses already collected."""
    shop = ctx.business
    if shop.pop("meal_shift", None) != ctx.tick or not paid:
        return
    gross, shop["meal_fraction"] = divmod(paid * 2 + shop.get("meal_fraction", 0), 5)
    if not gross:
        return
    supplies = (shop["meal_sales"] % 5 + gross) // 5
    account = "business:" + shop["id"]
    service = EconomicStateService(ctx.session)
    for source, target, amount, reason in (
        (SYSTEM_EXTERNAL_ACCOUNT, account, gross, "meal_service"),
        (account, SYSTEM_EXTERNAL_ACCOUNT, supplies, "meal_supplies"),
    ):
        if amount:
            await service.transfer_funds(
                run_id=ctx.run.id,
                tick_no=ctx.tick,
                from_account=source,
                to_account=target,
                amount_cents=amount,
                reason=reason,
                ref_type="business",
                ref_id=shop["id"],
            )
    shop["meal_sales"] += gross
    shop["sales"] += gross
    shop["costs"] += supplies
    shop["balance"] += gross - supplies
    ctx.emit(
        "town_business",
        location=shop["location_id"],
        business_id=shop["id"],
        action="meal_service",
        amount=gross,
    )


async def _settle(ctx, shop):
    cafe = shop is ctx.business
    if shop.get("last_business_tick", -1) >= ctx.tick:
        return
    service = EconomicStateService(ctx.session)
    account = "business:" + shop["id"]
    location = shop["location_id"]
    orders = shop.setdefault("orders", {}) if cafe else {}
    debts = shop.setdefault("wage_debts", {})
    workers = {}

    def emit(action, amount, actor=None, activity_id=None):
        ctx.emit(
            "town_business",
            actor=actor,
            location=location,
            business_id=shop["id"],
            action=action,
            amount=amount,
            activity_id=activity_id,
        )

    async def transfer(source, target, amount, reason, ref_type="business", ref_id=None):
        if amount <= 0:
            return 0
        return await service.transfer_funds(
            run_id=ctx.run.id,
            tick_no=ctx.tick,
            from_account=source,
            to_account=target,
            amount_cents=amount,
            reason=reason,
            ref_type=ref_type,
            ref_id=ref_id or shop["id"],
        )

    if "last_business_tick" not in shop:
        await transfer(SYSTEM_EXTERNAL_ACCOUNT, account, shop["balance"], REASON_SEED_CAPITAL)

    if cafe:
        for field in ("served", "lost", "visitors", "wait_minutes", "outdoor_sales"):
            shop.setdefault(field, 0)
        next_visit = shop.setdefault("next_visit", {})
        terrace = next(
            (
                p
                for p in ctx.state.get("projects", [])
                if p["id"] == "terrace"
                and p["status"] == "active"
                and ctx.world.current_time.hour < 21
                and not cafe_closed(ctx.world, location)
            ),
            None,
        )
        outdoor = terrace["seats"] if terrace else 0
        delivered = 0

        def record_sale(owner, price, key=None):
            nonlocal delivered
            shop["sales"] += price
            shop["balance"] += price
            shop["stock"] -= 1
            shop["served"] += 1
            if delivered and delivered <= outdoor:
                shop["outdoor_sales"] += price
                emit("outdoor_sale", price, owner, key)
            delivered += 1
            next_visit[owner] = (
                ctx.tick + (240 + ctx.world.tick_minutes - 1) // ctx.world.tick_minutes
            )
            buyers = ctx.state.setdefault("cafe_buyers", [])
            if owner not in buyers:
                buyers.append(owner)
            emit("sale", price, owner, key)

    for event in list(ctx.events):
        owner = event.actor_agent_id
        if event.run_id != ctx.run.id or event.tick_no != ctx.tick or owner not in ctx.residents:
            continue
        if event.event_type == "work":
            worker = ctx.world.agents.get(owner)
            if (
                worker
                and worker.workplace_id == event.location_id == location
                and not ctx.world.has_restriction(owner, "work_ban", scope_value="work")
            ):
                contract = employment(ctx, shop["id"], owner)
                if contract:
                    workers[owner] = contract["amount"] * ctx.world.tick_minutes
            continue
        if not cafe:
            continue
        payload = event.payload or {}
        key = payload.get("activity_id")
        if not isinstance(key, str) or not key:
            continue
        escrow = "escrow:" + key
        if event.event_type == "activity_started":
            if (
                payload.get("activity_type") != "drink_coffee"
                or (payload.get("target_entity_id") or event.location_id) != location
                or key in orders
                or len(orders) >= shop["stock"]
            ):
                continue
            buyer = await service.ensure_economic_state(ctx.world, owner, ctx.tick, ctx.run.id)
            price = shop["price"]
            if buyer.cash_cents < price:
                continue
            await transfer(agent_account(owner), escrow, price, "cafe_reserve", "activity", key)
            shop["visitors"] += 1
            orders[key] = {"owner": owner, "price": price}
            emit("reserve", price, owner, key)
        elif key in orders and orders[key]["owner"] == owner:
            price = orders[key]["price"]
            if event.event_type == "activity_interrupted":
                await transfer(escrow, agent_account(owner), price, "cafe_refund", "activity", key)
                shop["lost"] += 1
                next_visit[owner] = ctx.tick + 1
                emit("refund", price, owner, key)
            elif event.event_type == "activity_completed":
                await transfer(escrow, account, price, "cafe_purchase", "agent", owner)
                record_sale(owner, price, key)
            else:
                continue
            del orders[key]

    if cafe:
        # A walk-in needs a staffed counter and a free seat. Prepaid orders go first.
        controls = ctx.world.player_controls
        requests = {
            k
            for k, v in controls.items()
            if v and v["action_type"] == "buy" and v.get("counter") == location
        }
        waiting = [k for k in shop.setdefault("waiting", []) if k not in controls]
        reserved = {order["owner"] for order in orders.values()}
        present = {
            a.id
            for a in ctx.world.agents.values()
            if a.location_id == location
            and (a.id in requests or (a.id not in controls and a.workplace_id != location))
            and not a.movement
            and not a.activity
            and a.id not in reserved
            and a.id in ctx.residents
            and next_visit.get(a.id, 0) <= ctx.tick
        }
        open_now = workers and not cafe_closed(ctx.world, location)
        ctx.counter_available = bool(open_now and shop["stock"] > len(orders))
        if open_now and "meal_sales" in shop:
            shop["meal_shift"] = ctx.tick
        queue = (
            waiting + sorted(requests & present) + sorted(present - set(waiting) - requests)
            if open_now
            else waiting
        )
        shop["waiting"] = []
        for owner in queue:
            if owner in waiting:
                shop["wait_minutes"] += ctx.world.tick_minutes
            else:
                shop["visitors"] += 1
            price = shop["price"]
            buyer = await service.ensure_economic_state(ctx.world, owner, ctx.tick, ctx.run.id)
            if (
                open_now
                and owner in present
                and shop["stock"] > len(orders)
                and buyer.cash_cents >= price + 60
            ):
                if delivered < 1 + outdoor:
                    paid = await transfer(
                        agent_account(owner), account, price, "cafe_purchase", "agent", owner
                    )
                    if paid != price:
                        raise RuntimeError("Incomplete counter payment")
                    record_sale(owner, price)
                    if owner in requests:
                        controls[owner]["paid"] = price
                    continue
                if owner not in waiting and owner not in requests:
                    shop["waiting"].append(owner)
                    continue
            shop["lost"] += 1
            next_visit[owner] = (
                ctx.tick + (240 + ctx.world.tick_minutes - 1) // ctx.world.tick_minutes
            )
            emit("lost", 0, owner)

    for owner in sorted(workers):
        if not cafe:
            revenue = await transfer(
                SYSTEM_EXTERNAL_ACCOUNT,
                account,
                OFFICE_SERVICE_PER_MINUTE * ctx.world.tick_minutes,
                "office_service",
            )
            shop["balance"] += revenue
            shop["sales"] += revenue
            emit("office_service", revenue, owner)
        debts[owner] = debts.get(owner, 0) + workers[owner]
    for owner, due in list(debts.items()):
        worker_state = await service.ensure_economic_state(ctx.world, owner, ctx.tick, ctx.run.id)
        paid = await transfer(
            account, agent_account(owner), min(shop["balance"], due), REASON_WORK_INCOME
        )
        if paid:
            worker_state.last_income_tick = ctx.tick
            shop["balance"] -= paid
            shop["wages"] += paid
            emit("wage", paid, owner)
        if due == paid:
            del debts[owner]
        else:
            debts[owner] = due - paid
            if owner in workers:
                emit("arrears", due - paid, owner)
    shop["arrears"] = sum(debts.values())

    if workers:
        cost = await transfer(
            account,
            SYSTEM_EXTERNAL_ACCOUNT,
            min(
                shop["balance"],
                (ctx.world.tick_minutes + 4) // 5 if cafe else ctx.world.tick_minutes,
            ),
            "cafe_operating" if cafe else "office_operating",
        )
        if cost:
            shop["balance"] -= cost
            shop["costs"] += cost
            emit("operating_cost", cost)
    if cafe and workers:
        if shop["stock"] <= 4:
            quantity = min(12 - shop["stock"], shop["balance"] // 40)
            if quantity:
                cost = await transfer(account, SYSTEM_EXTERNAL_ACCOUNT, quantity * 40, "cafe_stock")
                shop["stock"] += quantity
                shop["costs"] += cost
                shop["balance"] -= cost
                emit("restock", cost)
        price = 180 if shop["stock"] <= 4 or shop["arrears"] else 150
        if shop.get("feedback_until", -1) >= ctx.tick and price == 150 and shop["balance"] > 0:
            price = 140
        if shop["price"] != price:
            shop["price"] = price
            emit("price_change", price)
    shop["last_business_tick"] = ctx.tick
