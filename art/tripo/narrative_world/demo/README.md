# Demo 资产批次

`catalog.json` 登记 60 件候选资产、三档三角面预算与积分上限。按 60 分估算共 3,600 分，另预留 360 分返工。离线计划只根据本地记录计算剩余额度，不能替代实际余额与报价核对。

每次扣费后在同目录 `studio.json` 以资产 ID 记录 `task`（任务 UUID）、`credits`（实际扣费）。导出后写入 `sha256` 并放置同名 GLB，例如 `A01.glb`。替换模型时将旧记录移到 `A01-r1`、`A01-r2` 等历史键，保留原扣费。

在仓库根目录运行。第一条只读对账。第二条只处理指定 ID，省略 `--names A01 A02` 可处理全部已到货且通过校验的模型。

```powershell
uv run --project backend --no-sync python scripts/assets/blender/build_street_lods.py art/tripo/narrative_world/demo --demo --plan
uv run --project backend --no-sync python scripts/assets/blender/build_street_lods.py art/tripo/narrative_world/demo --demo --names A01 A02
uv run --project backend --no-sync python tools/unreal/ue.py import
```

UE 从 `Saved/Automation/Demo` 导入已减面的资产，`models.json` 使用 `demo.A01` 等键。源文件变化后需重新减面，旧 LOD 无法通过哈希校验。

首次 `import` 先建立场景，再用独立 UE 进程每批导入最多 4 件 Demo 模型。基础场景就绪后，新模型到货或导入中断时可直接增量续跑。以下两条按需任选。

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py import --demo-only
uv run --project backend --no-sync python tools/unreal/ue.py import --demo-only --names A01 D01
```

增量导入复用 `models.json` 的建筑和街景，并合并已有的 `CafeProps.json`。每批对照源文件和三档 GLB 的 SHA-256，确认 UE 返回的面数与网格文件后再更新 `Demo/ue-lods.json` 和 `models.json`。失败时查看 `Saved/Automation/runs/<运行 ID>/demo-<批次>.log` 与 `events.jsonl`。重复运行只补缺失或已变更的批次项。同一工程一次运行一个导入命令。
