# UE5 AI-Native 开发流程与规范

Phase 12 的架构决策与工程规范。命令细节与排错顺序见 [UNREAL_AUTOMATION.md](UNREAL_AUTOMATION.md)；里程碑与阶段准入见 [roadmap.md](roadmap.md) Phase 12。

## 1. 定位：两个系统，一条边界

TrumanWorld 不是"用 UE5 重写的游戏"，而是**独立运行的社会仿真引擎 + 可替换的三维表现客户端**：

```
AI Coding Agent ── CLI / 文件 / 结构化日志（本规范 §3）
        │
World Definition（scenario bundle：地点/规则/外观/地图）
        │
┌───────┴────────┐
│ Python 仿真后端 │  事实源：决策、记忆、关系、经济、事件、世界时间
│  FastAPI       │
└───────┬────────┘
        │ WorldSnapshot / 回放 / (M2.2) HTTP
┌───────┴────────┐
│ UE5.9 客户端    │  表现：渲染、动画、寻路表现、镜头、交互锚点
└───────┬────────┘
        │
观察层：events.jsonl / TW_ 日志 / 截图 / world.json
```

**事实源表（Single Source of Truth）**——越界即 bug：

| 数据 | 权威来源 | UE5 允许做的事 |
|---|---|---|
| 居民身份 / 记忆 / 关系 / 经济 | Python 后端 | 只读展示 |
| 活动与资源占用 / 世界时间 / tick | Python 后端 | 只读展示，本地插值不改变到达事实 |
| 地图拓扑 / 地点 / 入口 | scenario bundle（经快照） | 只读展示 |
| 视觉资产（网格/材质/动画） | UE5 Asset Registry（`models.json` / `characters.json` 映射） | 拥有 |
| 骨骼姿态 / 镜头插值 / 灯光 | UE5 | 拥有 |

推论：UE 不写数据库、不做社会决策、不产生事件；一切表现层偏移（重合居民排开、建筑剖面退让）只存在于渲染坐标，逻辑坐标以快照为准且不回写。

## 2. AI-Native 的含义与五层体系

不只是"AI NPC 跑在 UE 里"，而是 **AI 能构建、控制、观察、验证这个世界**：

| 层 | 内容 | 现状 |
|---|---|---|
| L5 | 项目级 Skills / 开发规则（AGENTS.md、本文档） | 部分 |
| L4 | 统一工具接口：`ue.py` CLI（结构化 JSON 输出） | ✅ |
| L3 | 自动化与观察：build / import / characters / generate / snapshot / test / capture / replay / logs | ✅ |
| L2 | 引擎集成：Editor Python、Interchange、Automation Test、Commandlet | ✅ |
| L1 | UE5.9 引擎本体 | ✅ |

MCP 定位为 L4 的**实时交互备选**（编辑器已打开时的增量操作），不是基础依赖：先有经过验证的操作函数与 CLI，再考虑包 MCP 适配层。能用配置完成的操作不进编辑器，能用 CLI 完成的操作不开 MCP。

## 3. 开发闭环（每个 UE 功能的标准流程）

```
明确验收标准 → 改代码/配置 → ue.py build/import/characters
   → generate 或 snapshot（生成场景）→ test（状态断言）→ capture（截图证据）
   → logs / events.jsonl（诊断）→ 不达标则修复重跑
```

规则：

- **验收 = 确定性断言 + 视觉证据**。`test` 证明结构正确，`capture` 证明画面正确；两者缺一不可，进程退出码 0 不算数（错误级行即使伴随退出码 0 也判失败，已实现于 `ue.py execute()`）。
- **失败可回查**：每次执行有独立 run 目录（`Saved/Automation/runs/<UTC-ID>/`），重跑不覆盖历史；按 `step.failed → process.end → detail(TW_) → 原始日志行号` 的顺序定位。
- **同一 ID 贯穿全链**：资产 ID / Actor Tag 从 Blender 生成、Interchange 导入、场景生成到运行时日志全程一致（`TW_BLENDER_* → TW_CHARACTER_* → TW_CLIP → TW_ENTITY → TW_POSE → TW_PRESENT`），禁止依赖 UE 自动生成的对象名。
- **文本优先（Text First, Editor Generated）**：能表达为文本的（布局、放置、协议、配置）保存在 Python/JSON/YAML；复杂资产（动画蓝图、材质图、Sequencer）保留编辑器制作，但必须有可被 AI 查询的输入输出接口。`Content/Generated/` 全部可由脚本重建，不手改。

## 4. 工程规范

1. **C++ 承载逻辑，蓝图只做表现**；编辑器脚本（Content/Python）不进游戏运行时。
2. **契约先行**：UE 消费的快照字段由 `tools/unreal/fixtures/narrative.json` 锁定，`backend/tests/tools/test_unreal_snapshot.py` 用真实 API 校验，后端协议演进立即暴露而非静默漂移。地图版本（map_id + content_hash）不匹配拒载。
3. **外部输入全部校验**：坐标（有限值/范围）、tick（非负严格递增）、ID（可打印/唯一）、资产路径（`/Game/Generated/Automation/` 前缀白名单，禁 `..`）、枚举（movement.state 白名单）。校验失败带 ID 报错，不带堆栈猜测。
4. **时间尺度分离**：LLM 决策（事件级）≪ 仿真 tick ≪ UE 帧插值。渲染帧内不做任何决策或 IO。
5. **生成物可重建且幂等**：重复 `generate` / `import` 不产生重复对象（world.json 逐字节比对）；重建脚本输出统计与清单。
6. **回放优先于实跑**：排查行为问题用 fixture/replay 复现，不消耗 LLM 与真实 run。
7. **表现偏移不污染事实**：见 §1 事实源表。
8. **每功能有失败路径测试**：CLI 与投影层的单元测试（`tools/unreal/test_*.py`）覆盖静默失败、无效输入、路径穿越。
9. **资产入库先过 catalog**：`assets` 命令三源盘点（web/godot/blender），LFS 指针不算可用模型；外部下载模型先隔离检查再进受控目录。
10. **外部付费服务（Tripo 等）默认 dry-run**：预估积分 → 预算上限 → 任务 ID 落账 → 才允许提交；上传项目素材前需确认。

## 5. 框架选型决策（UE5.9）

| 框架 | 决策 | 理由 |
|---|---|---|
| Gameplay Framework / Subsystems / Gameplay Tags / Data Assets | 采用 | 数据驱动与语义统一的基础；Tags 应从后端协议生成而非三处手写 |
| StateTree（M3） | 已接入 Live | 每名居民独立运行 `ST_Resident`，按后端事件和本地路径切换等待、起身、接近、入座、执行和空闲。后端负责社会决策 |
| Smart Objects（M2.4、M3） | 已接入六处室内 | 有明确资源 ID 时优先映射对应槽位，其余按活动选择。先预约，到达后占用，换目标时释放。候位和局部避让只影响 UE 画面，见[小镇验收](../operations/TOWN_DEMO.md) |
| PCG（M5） | 采用 | AI 出语义/风格/约束，确定性布局算法出坐标，PCG 出实例；AI 不直接摆几千个 Actor |
| Interchange | 采用（已落地） | 静态 GLB 与骨骼角色的官方自动导入路径 |
| Mass Entity / MassAI | 暂缓 | 当前核心是有人格的少数居民；且引擎内标记 Experimental |
| GAS / Behavior Tree | 不用 | 技能与传统 NPC 决策不在本项目范围 |
| Lyra | 不直接套用 | 多人/战斗/复制机制与本项目无关，引入成本大于收益 |
| 参考项目 | CARLA、UnrealCV | 借鉴"外部程序控制/观察/重置/验证 Unreal 世界"的接口思想，不引代码 |

UE5.9 内置的 Experimental 工具（Unreal Assistant、MCP Client Toolset 等）已确认存在但未启用；启用前需单独评估。

## 6. 资产路线

**多来源路由，统一入库**（按 ID 寻址，`models.json` / `characters.json` 解耦来源）：

| 来源 | 适用 | 状态 |
|---|---|---|
| 现有 Web GLB（Three.js 程序化） | 建筑外观、植被、远景 | ✅ 已导入 5 件 |
| Blender 5.2 程序化（bpy） | 规则结构、建筑模块、骨骼角色（6 角色 × 18 动作已验证） | ✅ 已接入 characters 阶段 |
| Tripo 生成式（国内区 cn，余额按运行查询） | 复杂非规则道具（咖啡机/家具/车辆/食物） | 首批五件已在 UE 独立预览 |
| Fab / Quaternius / Kenney 等成品库 | 高质量建筑套件、植被、载具 | 后备，按授权评估 |

Tripo 接入要点（M2.3）：

- **CLI 优先于 SDK/自研 API 客户端**：开发期资产是离线一次性生产，不值得后端持有密钥；将来需要在线服务再换 SDK。
- 价格基线（国内区）：H3.1 图生 3D 含标准贴图 ¥2.10/次（30 积分），智能低模 +¥0.70；先无贴图筛选形、再对入围者贴图，可省约 20%。
- CLI 只读计划保留 200 分上限。国内 Studio 另计，首批 H3.5 每件实际 60 分。P2.0 两次试用只扣贴图和 PBR 各组合计 15 分，第三次完整生成扣 115 分。后续以提交页为准。
- **M2.3C–E** 已验证[本地批量复验](UNREAL_AUTOMATION.md#本地批量复验)、五件道具三级 LOD 和[咖啡馆性能对照](UNREAL_AUTOMATION.md#咖啡馆性能对照)。沿用原始 PBR 贴图，实例化仅用于对照实验。
- **M2.4** [咖啡馆街区接入](UNREAL_AUTOMATION.md#咖啡馆街区接入) 使用后端槽位 ID 映射 UE Smart Objects。室内显示坐标可单独调整，逻辑坐标与资源状态仍由后端提供。
- 美术统一：图生 3D 优先于文生（先二维概念图过风格关）；风格约束来自 `art/prompts/style.yml`，不散落在各调用点。

LFS 遗留：18 个原始模型对象远端 404 不可恢复；Blender 脚本重建能力已验证（含 3.2MB 小镇、9.5MB 场景、6 角色），重建产物与原始文件必须区分对待，不得冒充原件。

## 7. 后续方向的既定决策（备忘）

- **M2.1 回放语义**（已实现）：回放秒与引擎帧分离；`paused` 不等于冻结——activity=talk 时保持交谈动画；移动帧朝向由位移向量推导（`atan2(Δy,Δx) 转角度`）；连续两帧均暂停时位移 >0.1cm 判数据错误；速度超限记 warning 不中断。
- **AI 导演（M4）**：第一版不接 LLM，先做事件重要性 + 关系 + 空间的规则化机位选择（God/跟随/叙事/监视），LLM 只在更长的时间尺度上参与构图决策。
- **语义世界（M2.4/M5 前置）**：地点定义扩展 zones/facilities/affordances，但**复用 scenario bundle 既有字段**（location/zone/interaction_slots），不另造一套与后端不一致的世界描述。
- **观察面关系**：Web 控制台（导演操作）与 UE 客户端（观察/体验）长期并存，同一后端同时服务两者；UE 达到可替代水平前 Three.js 舞台不删除。

## M2.15 后的实现边界

- CLI 创建本轮证据目录。不得用共享目录的旧截图或终态判定成功。故障测试覆盖旧产物、错误终态、重复帧、超时和进程结束前读取事件。
- `ApplyWorldFrame` 接收 tick 和居民状态，`ApplyAgentClip` 处理动作。回放时钟、网络重试与截图调度留在调用方。Live 由 Python CLI 只读轮询，先验证完整快照，再更新实体集合并复用这条表现路径。
- 新增诊断使用稳定事件码和可解析字段；保留原始行号。详见 [验收与排错](UNREAL_AUTOMATION.md)。

- Live 的网络重试和单帧传递由 `tools/unreal/live.py` 管理。UE 只在游戏线程更新 Actor。断线标记 `stale` 和验收停止标记 `stop` 只在本次运行目录内有效。离线 check 保持独立，Live 验收单独提供后端 Run。
