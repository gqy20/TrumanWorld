# Demo 资产批次

本批次用 [60 张 ImageGen 参考图](../../../../docs/references/demo/) 在国内 Studio 以私有模式生成几何与贴图，导出 2K GLB。每次扣 60 分。首次 60 件共 3,600 分，E05、G03、G04 各重做一次以去除误生成的建筑，共扣 3,780 分，批次剩余 180 分。`catalog.json` 保存每件的三档三角面上限，`studio.json` 保存任务和校验值。离线计划只根据本地记录计算批次额度。

| 编号 | 用途 | 件数 | 积分 | LOD0 | LOD1 | LOD2 |
|---|---|---:|---:|---:|---:|---:|
| A | 栈桥、船只和海岸设施 | 8 | 480 | 91,970 | 35,072 | 12,270 |
| B | 广场、市集和街具 | 10 | 600 | 123,960 | 56,560 | 26,008 |
| C | 街区建筑 | 8 | 480 | 255,964 | 95,968 | 38,666 |
| D | 住宅和公寓 | 15 | 900 | 132,940 | 51,240 | 18,390 |
| E | 咖啡馆 | 9 | 600 | 72,964 | 30,062 | 12,360 |
| F | 办公室 | 6 | 360 | 45,974 | 17,774 | 5,972 |
| G | 绿化和海鸥 | 4 | 360 | 38,982 | 19,984 | 10,584 |
| 合计 | | 60 | 3,780 | 762,754 | 306,660 | 124,250 |

按每件一份统计，原始 GLB 合计 5,877,640 个三角面，UE 导入原件后为 5,877,638。B02 原件相差两面，三档减面后的 180 个模型均与 UE 实测一致。导入时允许原件减少最多千分之一（小网格至少容许两面），三档成品逐档严格比对。G04 海鸥远景仍有 5,796 面，扩大鸟群前应重做低模。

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
