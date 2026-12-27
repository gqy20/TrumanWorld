"""Read once under the existing run lock. A committed tick consumes its own input."""

from time import time
from sqlalchemy import select
from app.infra.settings import get_settings
from app.store.models import PlaySession


async def load_controls(session, run, world):
    if not get_settings().play_sessions_enabled:
        return
    leases = await session.scalars(
        select(PlaySession)
        .where(
            PlaySession.run_id == run.id,
            PlaySession.agent_id.is_not(None),
            PlaySession.expires > time(),
        )
        .execution_options(populate_existing=True)
    )
    world.player_controls = {
        lease.agent_id: lease.action if lease.queued_tick == run.current_tick else None
        for lease in leases
    }
