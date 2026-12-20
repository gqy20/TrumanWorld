"""Compatibility facade for store repositories."""

from app.store.repository_modules.agents import AgentRepository
from app.store.repository_modules.director_memories import DirectorMemoryRepository
from app.store.repository_modules.director_directives import DirectorDirectiveRepository
from app.store.repository_modules.dynamic_rules import (
    RuleDecisionLogRepository,
    RuleOverlayRepository,
    RuleProposalRepository,
)
from app.store.repository_modules.economic import (
    AgentEconomicStateRepository,
    EconomicEffectLogRepository,
    LedgerEntryRepository,
)
from app.store.repository_modules.events import EventRepository
from app.store.repository_modules.governance import (
    GovernanceCaseRepository,
    GovernanceRecordRepository,
    GovernanceRestrictionRepository,
)
from app.store.repository_modules.llm_calls import LlmCallRepository
from app.store.repository_modules.locations import LocationRepository
from app.store.repository_modules.market import AssetRepository, MarketListingRepository
from app.store.repository_modules.memories import MemoryRepository
from app.store.repository_modules.relationships import RelationshipRepository
from app.store.repository_modules.runs import RunRepository
from app.store.repository_modules.world_stats import WorldStatsRepository

__all__ = [
    "AgentEconomicStateRepository",
    "AgentRepository",
    "AssetRepository",
    "DirectorDirectiveRepository",
    "DirectorMemoryRepository",
    "EconomicEffectLogRepository",
    "EventRepository",
    "GovernanceCaseRepository",
    "GovernanceRecordRepository",
    "GovernanceRestrictionRepository",
    "LedgerEntryRepository",
    "LlmCallRepository",
    "LocationRepository",
    "MarketListingRepository",
    "MemoryRepository",
    "RelationshipRepository",
    "RuleDecisionLogRepository",
    "RuleOverlayRepository",
    "RuleProposalRepository",
    "RunRepository",
    "WorldStatsRepository",
]
