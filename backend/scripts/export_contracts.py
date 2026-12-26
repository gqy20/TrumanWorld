"""Export the HTTP response and its navigation subtree from the API models."""

import json
from pathlib import Path

from app.api.schemas.simulation import WorldMapTopologyResponse, WorldSnapshotResponse

WORLD = Path(__file__).resolve().parents[2] / "contracts/world"
MODELS = {"snapshot": WorldSnapshotResponse, "map": WorldMapTopologyResponse}


def export() -> None:
    WORLD.mkdir(parents=True, exist_ok=True)
    for name, model in MODELS.items():
        schema = model.model_json_schema(mode="serialization")
        (WORLD / f"{name}.schema.json").write_text(
            json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    export()
