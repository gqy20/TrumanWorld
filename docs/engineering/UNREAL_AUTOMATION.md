# UE5.9 沙盒自动化（M0 / M1 / M1.5 A–B / M1.6 / M2.0 / M2.1 / M2.15 / M2.2）

Windows x64，预编译 UE 5.9、Visual Studio C++ x64、Windows SDK、Python 3.13。无需启动后端、数据库或 LLM。所有命令从仓库根执行。关闭此工程的编辑器后串行运行，避免地图、DLL 和日志被占用。不要在沙盒生成目录中保存手工资产。

```powershell
python tools/unreal/ue.py check
```

也可用 `make ue-check`。自动查找常见的 `Epic Games/UE_5.9`、`EPIC/UE_5.9` 安装目录；自定义路径可在当前 PowerShell 会话指定 `$env:UE_ROOT = 'G:\EPIC\UE_5.9'`，不要包含末尾的 Engine。各阶段按行输出 JSON，失败返回非零退出码。常规阶段超时为 15 分钟，首次加载着色器可能较慢。

## 人物生成前置条件

安装 uv、同步 backend 项目环境及 Blender 5.2。CLI 优先使用 `BLENDER` 指定的完整 exe 路径，其次查找 `.tools/blender/blender.exe` 和用户目录 `.local/bin/blender-5.2*/blender.exe`。`characters` 只写入 Saved/Automation/characters 和生成资产目录，不改动旧 Godot 模型或 LFS 指针。首次创建沙盒先执行 check。

排查角色问题时按 `TW_BLENDER_START/OK → TW_CHARACTER_BEGIN → TW_CHARACTER_ASSETS → TW_CLIP → TW_ANIMATION → TW_PLAYBACK` 查找同一角色。Blender 与引擎各有原始日志；前者核对 ID，后者核对网格数、动作名、时长和骨架。每名角色独立骨架，未假设不同角色可直接共享 UE Skeleton。运行时抽测的播放时间是定位验证，不是逐帧动画质量评分。

## 单步排查

用 `python tools/unreal/ue.py <命令>` 单独执行。`check` 顺序执行前十项，失败即停。下列路径相对 `unreal/TrumanWorldUE/`。

|命令|完成条件|
|---|---|
|`doctor`|检查引擎、VS 编译器、UBT 与 Win64 SDK；实际兼容性由 build 验证|
|`build`|构建 TrumanWorldUEEditor Win64 Development，最多 3 个并行任务|
|`import`|刷新资产清单并用 Interchange 导入 Web 静态 GLB，写入 `Saved/Automation/models.json`|
|`characters`|调用已有 Blender 角色构建器，按骨架合并并检查角色与动作，输出 `Saved/Automation/characters.json`|
|`generate`|独立 Python Commandlet 重建 `/Game/Generated/Automation/Sandbox` 和两个基础体材质实例，再加载检查|
|`inspect`|另起进程读取已保存关卡，校验标签、几何体位置、网格与材质，导出 `Saved/Automation/world.json`；不生成资产|
|`test`|以 `-game -NullRHI` 运行 `TrumanWorld.Sandbox`，断言九个标签各一次、三个导入对象各有一个盒碰撞且玩家使用沙盒机位|
|`capture`|使用 `-RenderOffscreen` 离屏渲染，固定机位请求截图后退出，检查 `Saved/Automation/runs/<ID>/Sandbox.png` 为新 PNG；需要桌面及 GPU|
|`snapshot`|读取 narrative_world 快照，在空关卡中运行时生成地点、道路和居民，输出 `Saved/Automation/runs/<ID>/Snapshot.png`|
|`replay`|以合成相遇脚本驱动同一批 Actor 多帧移动，内部连跑两次并逐字节比对 `replay-final.json`，每次输出三张 `Replay*.png`；详见下方 M2.1|
|`assets`|仅盘点三类资产，写入 `Saved/Automation/assets.json`，不启动编辑器|
|`run`|以同一机位打开独立游戏窗口，关闭窗口后返回；不是打包版|
|`live`|只读观察一个真实 Run，需传 `--run-id UUID`。独立命令，不包含在 check 中。|
|`logs`|读取最新的 `events.jsonl`，用 `logs --run-id <ID>` 指定历史执行|

## 模型来源与导入边界

- `tools/unreal/catalog.py` 扫描 Web、Godot 与 Blender 目录。Web 复用 GLB 根节点的 `extras.assetId`，其他文件以仓库相对路径索引。LFS 指针显示为 `lfs_pointer`，不能作为模型加载。源文件重建见 [资产管线](ASSET_PIPELINE.md)，重建不等同于恢复原始 LFS 对象。
- `import` 仅用于受信任的 `frontend/public/world` 顶点色静态 GLB（+Z 朝前、三角形、无外部缓冲和贴图）。不是任意下载模型的通用导入器。每个文件使用唯一文件名，合并为一个原生 Static Mesh，统一使用 `M_VertexColor`。盒碰撞是展示代理，不适用于可进入的建筑。不要将外部模型直接放入此目录。
- 首次运行或清空 Saved 后必须先 `import` 再 `generate`；`check` 自动包含这两步。重导覆盖专用目录中的同名资产，不删除旧资产。`models.json` 映射 ID 到 UE 对象路径；`world.json` 是使用这些资产的关卡实例，不是资产总表。

## 修改与复验

- 编辑 `Content/Python/sandbox.py` 的 `SHAPES` 修改布局（位置单位厘米，缩放相对引擎基础体）。住宅、咖啡馆和橡树由 `PLACEMENTS` 指定资产 ID、底面中心 X/Y 和展示高度（厘米）。按包围盒等比缩放，正面朝向道路。Alice 与 Bob 使用骨骼角色，验证 idle、walk、talk 及暂停恢复。使用 Actor Tag 而非自动生成对象名。新增对象时同步更新 C++ 测试。
- 重新执行 `generate`、`inspect`、`test` 和 `capture`。检查截图与 JSON，不能把进程正常退出等同于画面正确。重复生成时比较 `world.json`，不要求 `.umap` 二进制一致。
- `Content/Generated/Automation` 为可覆盖、可重建的保留目录。手工地图放在其他目录，用 Git LFS 管理。编辑器默认打开引擎 Entry 空地图，生成后可在内容浏览器打开 `Generated/Automation/Sandbox`。
- 调整 C++ 后从 `build` 开始。CLI 的失败路径可用 `python -m unittest discover -s tools/unreal -v` 单独测试。不要并发执行多个命令写同一结果；失败后不要将上一次成功的 JSON 或截图当成新证据。
- 当前只验证静态沙盒，不提供实时世界同步、AI 决策、寻路或打包。编辑器脚本不进入游戏逻辑。

## AI 排错顺序

每次调用的首行输出 `run` 和 `trace`。`Saved/Automation/runs/<UTC-ID>/` 保留本轮的 `events.jsonl` 和各子进程独立的 `.log`，失败重试不会覆盖上一轮。先从 `step.failed` 找阶段和异常堆栈，再看 `process.end` 的退出码、缺少的成功标记、耗时、警告数和首批错误行号。根据 `detail` 中的 `TW_` 标记查资产 ID、Actor、相机与截图请求，最后按行号回查原始日志。错误级别的 UE 诊断即使进程返回 0 也会阻止验收。

运行日志只在本地保存，不传完整环境变量或账户信息。原始工具输出和路径可能包含本机信息，分享前检查脱敏。历史日志按需手工清理；场景清单和截图是最新结果，不应拿来证明历史运行。

## M2.0：从快照运行

```powershell
python tools/unreal/ue.py snapshot --fixture tools/unreal/fixtures/narrative.json
```

默认样本来自隔离 SQLite 的 FastAPI 测试客户端：创建默认 run 后 GET `/api/runs/{id}/world`，取 tick 0，仅保留渲染所需字段并将 run UUID 统一替换为 fixture。可传入同版本本地完整响应，不需要启动实时服务。使用前先运行 check 构建模型、动作和材质。入口读取 `scenarios/narrative_world/map/world-map.json`，核对 map_id 与 content_hash，按入口节点关联地点，不能将快照中的网格 x/y 直接当米。

`tools/unreal/snapshot.py` 将米制 (x,y,z) 转成 UE 厘米 (-z,x,y)×100，写 `Saved/Automation/runs/<ID>/scene.json`；C++ 在 Entry 关卡加载该计划，按角色骨架检查动画。仅支持 narrative_world 的单帧，运动状态选择步行动作，不移动逻辑位置；暂停时停止动画，未知表现回退 idle。为便于观察，重合角色横向排开，建筑统一退让 215 cm，商场临时复用咖啡馆，路段是示意带而非可导航路网。逻辑坐标不回写后端。

先查 `snapshot.plan` 的 simulation_run、tick、实体数，再按同一 ID 对照 `TW_ENTITY`（输入坐标和资产）、`TW_PRESENT`（显示坐标）、`TW_POSE`（动作和播放状态）、`TW_MATERIAL`（建筑材质）。`TW_SNAPSHOT_READY` 的角色、地点、道路计数必须与输入一致。加载失败时检查最后一个实体、生成资源和地图版本。原始用户快照只在本地使用，不提交带人物资料或对话的快照。

## M2.1：多帧回放

```powershell
python tools/unreal/ue.py replay
```

基于 narrative fixture 合成相遇脚本（海湾路双人行道：Alice 东行、Bob 西行，t=3s 相遇转暂停交谈，t=8s 保持，t=11s 恢复通行互相经过，t=14s 各自到达转 idle；其余四名居民保持真实初始位置）。`tools/unreal/replay.py` 的校验：回放秒从 0 严格递增、tick 严格递增、Run/路网/地点/居民集合不变、两端都暂停时位移 >0.1cm 判错（从暂停帧恢复移动合法）、速度 >10m/s 记 warning、`paused` 且 activity=talk 保持交谈动画、移动段朝向由 UE 位移向量 `atan2(dY,dX)` 推导并回写出发帧。

C++ 以 30Hz 按回放秒线性插值位置，跨帧精确落位并输出 `TW_FRAME_APPLIED` 与逐居民 `TW_AGENT_POSITION`；动作变化记 `TW_AGENT_TRANSITION`，播放状态翻转记 `TW_ANIMATION_CHANGED`，落位偏差 >1cm 记 Error 级 `TW_POSITION_DRIFT`（会阻断验收）。回放 Actor 关闭碰撞保证确定性。命令内部连续执行两次回放并逐字节比较 `Saved/Automation/runs/<ID>/replay{1,2}/replay-final.json`，不一致即失败；在 1.5s / 9s / 13.5s 采样 `Replay000-002.png`。回放秒独立于仿真 tick 与引擎帧率。

演示数据是合成的（日志 `source=synthetic_encounter`），禁止当作真实历史引用；接入真实回放时替换为同 run 连续快照序列即可，校验逻辑不变。排错先看 `replay.plan` 事件的帧数/时长/告警，再按同一 ID 对照 `TW_AGENT_POSITION → TW_AGENT_TRANSITION → TW_FRAME_APPLIED`。

## M2.15 运行证据与排错

请通过 CLI 启动。它创建独占目录并传入 `-TWEvidence=<ID>`。快照与回放计划分别为 `scene.json`、`replay-scene.json`。每次回放退出后把本轮终态和三张图移入 `replay1/` 或 `replay2/`，失败时检查运行根目录中的未归档文件。资产目录和生成清单仍共享，避免并发重建资产。

1. 运行中查看 `Get-Content <trace> -Wait`。每约 10 秒检查 `process.health` 的日志字节数、行数和最近应用 tick。心跳只能证明采集器仍在工作。
2. 按 `component` 分开两次执行。检查 `process.end.applied_ticks` 是否与计划逐项相等；按 `warning_sources` 定位重复告警。错误行、缺失标记、超时或非零退出均阻断验收。
3. 终态逐居民检查 clip 名称及位置误差 ≤0.01 cm，再比较两次终态字节。截图检查固定文件名、PNG 签名与结束块；构图和动作仍需查看图片。两次终态相同不代表中间轨迹一致。

字段与保留约定见 [可观测性规范](../operations/OBSERVABILITY.md#ue-自动化)。

## M2.2 实时观察

先用 `check` 构建客户端和资产。启动后端，在控制台选择 narrative_world 的 Run，复制其 UUID。以下命令在仓库根目录的 PowerShell 运行。

```powershell
$runId = Read-Host "仿真 Run UUID"
python tools/unreal/ue.py live --run-id $runId
# 离屏验收，首帧消费后计时，结束时保存 Live.png
python tools/unreal/ue.py live --run-id $runId --duration 30
```

默认 `--api http://127.0.0.1:18080/api`。CLI 只发 GET，不启动或推进仿真。交互模式关闭窗口即可退出；切换 Run 时退出并用新 UUID 重启。CLI 和 UE 需在同机运行，当前不支持需凭据的后端或独立打包运行。

- Python 每约一秒请求一次世界快照，沿用 snapshot 投影与本地角色清单。只将表现数据原子发布到本轮 `live.json`。UE 应用成功后删除该文件，消费前不覆盖。首帧等待上限 120 秒，之后每帧 15 秒。
- 完全重复的投影只记接收事件。同 tick 的状态、倍速或成员变化仍会应用。连续 tick 在 1 秒内插值位置，跳帧直接同步。全局暂停冻结动画，单人移动暂停仍可交谈。
- 首次连接失败退出；建连后网络错误、429、5xx 或旧帧触发过期提示并保留画面，按 1/2/4/8 秒退避。恢复后重发完整投影。Run、地图哈希、路网、地点或资产不兼容时终止。离屏计时结束仍断线判失败。
- 在 Web 暂停、调整倍速、恢复，并短时中断连接。按 request_id 核对 `live.received` 与 `TW_LIVE_APPLIED`，按 tick 和 agent_id 核对动画。检查 `TW_LIVE_CONNECTION` 的 stale 从 1 恢复到 0。静止的 Run 也可通过离屏截图检查，验收世界推进时须另确认 tick 增长。

排障时检查本次 `live.log`。若前一次 CLI 异常终止且其 UE 仍在运行，按进程命令行的 `-TWEvidence=<ID>` 确认归属，在对应的运行目录创建空文件 `stop` 请求该实例截图并退出。多个编辑器实例可能争用插件监听端口，不要忽略错误日志。
