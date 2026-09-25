# Engineering Roadmap

本文档记录近期工程重构路线，重点围绕 persistence、simulation tick、事务边界和测试质量。

## 1. 当前阶段

当前阶段目标：把 simulation tick 的核心写入链路整理成可测试、可组合、可回滚的结构。

已完成：

- repository 拆分，降低单文件复杂度。
- 为 repository 增加事务友好的 `add*` / `set*` / `*_no_commit` 方法。
- `PersistenceManager.persist_tick_results` 事务化。
- `TickEventWriter.persist` 事务化。
- `TickPersistenceCoordinator` 抽出并覆盖失败回滚语义。
- day boundary 主业务写入事务语义已明确。
- scenario updater no-commit 入口已拆分。
- store 测试 warning 已清理。
- 前端测试修复，恢复 frontend suite 稳定性。
- 提交信息规范写入 `AGENTS.md`。

当前状态：

- 后端全量测试通过：`637 passed, 8 skipped`。
- 前端全量测试最近通过：`57 suites / 280 tests passed`。
- 后端全量测试无 coroutine `RuntimeWarning` summary。

## 2. Roadmap

### Phase 1: Tick persistence 原子性

状态：已完成。

目标：

- tick result 写入失败时不留下半写入数据。
- event writer 写入失败时不留下半写入 event。
- repository 支持上层事务组合。

已完成事项：

- `persist_tick_results` 原子化。
- `TickEventWriter.persist` 原子化。
- 相关失败回滚测试补齐。

后续补强：按新增场景持续补充对应 rollback 测试。

### Phase 2: `SimulationService.run_tick` 拆分

状态：已完成。

目标：

- 让 `SimulationService` 回到 orchestration 角色。
- 将 tick 写入细节抽到独立 coordinator。
- 明确 run tick、agent location、event、memory、relationship、scenario state 的统一提交边界。

建议 TDD 起点：

- event writer 失败时，run tick 不应提前变更。（已覆盖）
- agent location 写入失败时，不应写入 event。（已覆盖）
- scenario state update 失败时，event / memory / relationship 应一起回滚。（已覆盖）

候选产物：

- `backend/app/sim/tick_persistence_coordinator.py`（已创建）
- `backend/tests/sim/test_tick_persistence_coordinator.py`（已创建）

已完成事项：

- 抽出 `TickPersistenceCoordinator` 承接 tick 写入阶段。
- 将 agent location、run tick、event writer 放进同一写入事务。
- 补充 coordinator 独立测试，覆盖 location 写入失败短路和外部已有事务复用。
- 移除 coordinator 内部预提交，避免提前提交外部 pending change。
- 补充 writer 集成回归测试，覆盖 scenario state update 失败时 event / memory / relationship 一起回滚。
- 保留 day boundary 作为后续独立语义分析对象，暂不强行并入 tick 写入事务。

### Phase 3: Day boundary 写入语义

状态：已完成。

目标：

- 明确 day boundary 与 tick persistence 的失败恢复关系。
- 防止 daily memory / plan / economic effect 重复写入。
- 为可重试任务建立幂等基础。

关键问题：

- day boundary 失败是否回滚当前 tick？
- day boundary 是否应该成为独立可重试任务？
- 哪些写入需要幂等 key？

建议先做：

- 列出 day boundary 写入清单。（已完成）
- 补失败测试，锁定当前期望。（已完成）
- 再决定事务边界。（已完成）

已完成事项：

- evening reflection 的 daily reflection memory 写入与 memory promotion 合并到同一事务。
- 补充 promotion 失败回滚测试，确保 promotion 失败时 reflection memory 不会半写入。
- 补充 morning planning 回归测试，确保 plan memory 写入失败时 `agent.current_plan` 不会半更新。
- 在重构计划中整理 day boundary 写入清单，明确 LLM call telemetry 为 best-effort。
- 补充 `LlmCallWriter` 测试，锁定 telemetry 持久化失败不抛出异常的契约。

### Phase 4: Scenario updater 事务规范

状态：已完成。

目标：

- scenario updater 默认不拥有 commit。
- 调用方负责事务边界。
- 独立调用入口可以保留，但需要显式命名或包装。

已处理：

- `BundleWorldStateUpdater.persist_subject_alert` 已适配 `TickEventWriter` 受管事务。
- `BundleWorldStateUpdater` 已拆分 `apply_subject_alert()` no-commit 入口和 `persist_subject_alert()` 独立提交入口。
- `BundleWorldScenario.update_state_from_events()` 已改用 no-commit 入口，避免提交外部 pending change。
- 已补充场景更新复用外部事务的回归测试。
- 已补充 bundle seed / open world seed 的失败回滚测试，锁定最终 commit 失败时不留下半初始化数据。

待处理：

- 新增 scenario updater 时继续遵守 no-commit / persist 独立入口拆分。
- 新增 seed 策略时补失败回滚测试。

### Phase 5: 测试质量清理

状态：已完成。

目标：

- 清理后端全量测试 warning。
- 将 store 层测试 setup 改成 async 风格。
- 提升事务测试的失败信号质量。

优先项：

- `tests/store/test_agent_economic_state.py`（已清理）
- `tests/store/test_economic_effect_log.py`（已清理）
- `tests/store/test_governance_case.py`（已清理）

已完成事项：

- 将上述 store 测试中的 async session fixture 改为 `pytest_asyncio.fixture`。
- 将模型创建测试改为 async 测试并 `await db_session.commit()`。
- 后端全量测试已无 coroutine `RuntimeWarning` summary。

### Phase 6: 世界舞台像素化（观察表现层）

状态：已完成首轮改造。

背景：世界页原有的 R3F voxel 舞台观感偏向"没做完的 3D"。参考 A Short Hike（真低分辨率渲染 + 有序抖动）、HD-2D（像素素材 + 3D 空间）与 RimWorld / Townscaper（定向光塑造立体感）的做法，把舞台改造成像素风小镇观察台。

已完成事项：

- 像素化渲染管线：场景渲染进低分辨率 RenderTexture，最近邻放大，Bayer 4×4 有序抖动色阶量化 + 饱和度/暗角，舞台右下角可开关对比（`pixel-look-effects.tsx`）。
- 相机从 45° 等距改为正南 3/4 俯视，世界横轴在屏幕上保持水平（`camera-controller.ts`）。
- 布局街区网格化：地块吸附 4 单位粗网格、矩形地块/台地、道路统一曼哈顿 A* 横平竖直；authored 导航只决定地块期望位置（`plot-layout.ts` / `road-graph.ts`）。
- 光照改为定向光主导：压低半球环境光、拉长投影，补偿正南视角下的立体感（`visual-system.ts`）。
- 居民从程序化体素小人改为程序化像素精灵：16×22 手工像素稿、按居民稳定配色、idle/walk 帧动画、2Hz 离散呼吸、贴地阴影（`pixel-sprite.ts` / `agent-layer.tsx`）。
- 材质纹理：屋面 cone 瓦片横纹（错缝双色带）、草地衬底噪点颗粒，确定性散列生成（`pixel-textures.ts`）。
- 落地感与氛围：建筑/行道树径向接触阴影、海面波光漂纹（3Hz 离散步进）、傍晚/夜晚路灯暖晕（`stage-effects.tsx`）。
- 舞台 HTML 覆盖层（对话气泡、活动标签、工具按钮）改为硬边框 + 硬投影的像素风容器。
- 无限草地衬底 + 平移范围限制在世界边界 1.75 倍内；移除距离雾与错位装饰道路出口。

后续候选（未排期）：

- 像素精灵升级为 MMX 管线生成的手绘风帧（当前为程序稿），或补 4 方向精灵。
- 建筑立面细节（招牌、窗台灯串）与更多街道家具密度。
- 天气表现（雨、云影）与昼夜过渡的像素化氛围。
- 像素硬边 UI 语言扩展到舞台以外的控制台页面。
- Godot 3D 客户端线与像素舞台的关系收敛（保留 labs 实验或归档）。

## 3. 执行节奏

每个阶段按这个节奏推进：

1. 先写失败测试。
2. 最小实现让测试通过。
3. 跑相关测试。
4. 跑格式与静态检查。
5. 对核心事务边界变更跑后端全量。
6. 用 Conventional Commits 提交。

推荐提交粒度：

- `test(sim): cover run tick rollback behavior`
- `refactor(sim): extract tick persistence coordinator`
- `refactor(scenario): make state updater transaction aware`
- `test(store): await async session commits`
- `docs(engineering): update persistence refactor roadmap`

## 4. 近期优先级

P0:

- 保持事务回归测试作为新增写入路径的准入条件。
- 将过长核心文件纳入重构队列，优先处理 `backend/app/sim/persistence.py` 和大型 sim 测试文件。

P1:

- 更新 `CURRENT_ARCHITECTURE.md` 中 persistence / tick 写入边界说明。
- 继续观察 day boundary 是否需要独立重试任务。
- 建立测试数据 factory / builder，减少各测试文件重复手写 run、location、agent、event。
- 默认后端测试命令已调整为排除 `integration`，真实 SDK / PostgreSQL 测试使用 `make backend-integration-test`。

P2:

- 将本轮重构经验沉淀到贡献指南或开发文档。
- 前端补充关键页面级用户流测试，并增强 Phaser scene 的行为断言。（进行中：已开始补首页运行列表用户流）

## 5. 维护性审计补充

本轮审计关注两个问题：是否存在过长脚本或文件影响维护，以及当前测试体系是否规范、优雅并贴合项目。

### 5.1 长文件与脚本

结论：

- Shell 脚本本身不是当前主要风险。`scripts/railway-bootstrap.sh` 约 164 行，`Makefile` 约 261 行，仍在可维护范围内。
- 第一轮治理已完成：simulation persistence、前端地图、Phaser scene 与后端长测试文件都已完成主要职责拆分。
- 剩余风险从“单文件过长”转为“后续新增功能是否继续沿用 helper / 主题文件边界”。

治理前重点文件：

- `backend/app/sim/persistence.py`：集中处理 tick 事件、记忆、关系、治理记录、治理 case、经济状态等写入，职责过密。
- `backend/tests/sim/test_service_runtime.py`、`backend/tests/sim/test_scenarios.py`、`backend/tests/sim/test_service_isolated.py`：测试文件过长，重复造数较多，定位失败成本偏高。
- `frontend/components/town-map.tsx`：同时承担布局计算、小地图、缩放拖拽、节点渲染和交互。
- `frontend/components/phaser/world-scene.ts`：同时承担 Phaser scene、纹理、节点同步、动画、tooltip 和视觉规则。

当前状态：

- `backend/tests/sim/test_scenarios.py`、`backend/tests/sim/test_service_runtime.py`、`backend/tests/sim/test_service_isolated.py` 已完成第一轮主题拆分，当前均低于 1000 行。
- `backend/app/sim/persistence.py` 已将 governance、relationship、memory、economic 写入逻辑下沉到专门模块。
- `frontend/components/town-map.tsx` 与 `frontend/components/phaser/world-scene.ts` 已拆出 hooks、子组件和 Phaser helper 模块。

建议拆分顺序：

1. 先拆测试辅助，将常见 run / location / agent / event 创建逻辑沉淀为 factory。
   - `make_run_with_location_agents` 已加入 `backend/tests/factories.py`，用于收敛 service runtime 测试里重复的 run/location/agent 组合造数。
   - `create_isolated_sqlite_engine` 与 `build_scheduler_service` 已加入 `backend/tests/sim/helpers.py`，用于收敛 isolated service 测试里的内存 DB 与 scheduler runtime 初始化。
   - `build_orchestrator` 已加入 `backend/tests/sim/helpers.py`，用于收敛 isolated service 测试里的 runtime/orchestrator 构造。
   - bundle fixture 写入辅助已下沉到 `backend/tests/sim/helpers.py`，用于复用 scenario/world/agent YAML 测试数据。
   - `test_scenarios_open_world.py` 已拆出，承接 open world、scenario factory 与 runtime allowed actions 相关测试；`test_scenarios.py` 已降到 1000 行以内。
   - `test_service_runtime_relationships.py` 与 `test_service_runtime_conversations.py` 已拆出，承接 relationship/conversation 相关 service runtime 测试。
   - `test_service_isolated_prepare_intents.py` 已拆出，承接 prepare_intents_from_data 相关 isolated service 测试；`test_service_isolated.py` 已降到 400 行以内。
2. 再拆 `PersistenceManager`，让当前类只保留事务编排，具体写入逻辑下沉到 memory、relationship、governance、economic 等小模块。
   - `governance_persistence.py` 已抽出，承接 governance records / cases 写入。
   - `relationship_persistence.py` 已抽出，承接 relationship upsert / impact annotation。
   - `memory_persistence.py` 已抽出，承接 memory record 构建、routine memory 合并与 relationship strength 预加载。
   - `economic_persistence.py` 已抽出，仅承接确定性的 tick economic state 写入。
   - 未完成的自由动作 consequence / state delta 链已删除；当前运行时只接受 `move`、`talk`、`work`、`rest`，后续业务动作必须以确定性用例重新设计。
3. 最后拆前端地图组件，把纯计算、交互 hook、子视图组件和 Phaser 渲染辅助分离。
   - `world-scene-style.ts` 已抽出，承接 Phaser 场景的尺寸常量、颜色/纹理 key、glyph/marker、palette 合并与箭头角度计算。
   - `town-map-utils.ts` 已抽出，承接 SVG 地图常量、地点样式、坐标缩放、viewBox clamp、地图节点/连线/移动路径构建。
   - `town-mini-map.tsx` 已抽出，承接小地图渲染、点击导航与视口框拖拽。
   - `use-speech-bubbles.ts` 已抽出，承接 talk/speech 事件气泡、去重、自动过期与数量上限。
   - `use-night-skip-banner.ts` 已抽出，承接夜晚跨天提示的检测、显示状态与自动隐藏。
   - `use-town-map-viewport.ts` 已抽出，承接 SVG viewBox、缩放、重置、地图聚焦、拖拽平移与滚轮缩放。
   - `town-location-node.tsx` 已抽出，承接地点节点、热力层、居民头像与对话气泡渲染。
   - `world-scene-geometry.ts` 已抽出，承接 Phaser 场景的世界坐标映射与 agent slot 坐标计算。
   - `world-scene-textures.ts` 已抽出，承接 Phaser ground、building、agent pixel texture 的生成与 ensure 逻辑。
   - `world-scene-sync.ts` 已抽出，承接 Phaser location、agent、move trail、speech bubble 节点同步与 stale node 清理。
   - `world-scene-interactions.ts` 已抽出，承接 Phaser 高亮刷新、相机聚焦、tooltip 与点击反馈动画。
   - `world-scene-stage.ts` 已抽出，承接 Phaser 舞台外壳创建、ambience 同步与 stage theme 应用。

### 5.2 测试体系

结论：

- 后端测试体系整体规范，覆盖面和项目适配度较高，已覆盖 api、sim、store、scenario、agent、director、integration 等边界。
- 前端测试体系基础可用，覆盖了 lib 和部分组件，但更偏单元层，关键页面流和复杂可视化交互保护不足。
- 当前问题不是“没有测试”，而是测试可维护性和质量门禁还需要提升。

已具备的优点：

- `backend/tests/conftest.py` 提供了 async DB session、ASGI client、默认 heuristic backend 和 scheduler cleanup。
- `backend/pyproject.toml` 已声明 `integration` marker，并配置了 coverage。
- `frontend/jest.config.ts` 使用 Next.js Jest 配置，覆盖 `__tests__` 和 `*.test.*` 文件。
- 后端测试与业务模块基本同构，能反映项目真实边界。

前端测试边界：

- 页面级用户流测试放在 `frontend/app/__tests__/`，优先覆盖 route entry、provider 数据流、URL 状态变化和用户可见结果；复杂渲染 runtime 可用轻量 mock，避免测试耦合 canvas / Phaser 生命周期。
- 普通 React 组件测试放在就近 `frontend/components/__tests__/`，覆盖 props、可访问操作、空态、错误态和业务分支。
- Phaser 测试按 helper 边界拆在 `frontend/components/phaser/__tests__/`：`world-scene-geometry` 覆盖坐标映射，`world-scene-sync` 覆盖节点创建/更新/清理和事件绑定，`world-scene-interactions` 覆盖高亮、tooltip、相机聚焦，`world-scene-textures` / `world-scene-stage` 覆盖纹理与舞台外壳。
- 新增 UI 或可视化逻辑时，优先补“用户能看到或触发的结果”；只有纯计算、Phaser 节点同步、纹理生成这类不可直接经 DOM 稳定验证的逻辑，才落到 helper 单元测试。

主要改进点：

- 大型测试文件需要按行为主题拆分，减少单文件上下文负担。
- 测试数据创建应统一封装，避免每个测试重复构造 SQLAlchemy model。
- 避免在普通行为测试中过多调用私有方法；私有方法测试应优先转成 public behavior 测试。
- 默认测试命令应区分 fast unit/integration/live SDK，避免日常测试受外部环境影响。
- 前端应补充页面级用户流测试，并让 Phaser 测试验证关键对象数量、坐标同步、事件回调等行为。

本轮执行结果：

- `test_scenarios.py` 已从约 1285 行降到 950 行，并拆出 `test_scenarios_open_world.py`。
- `test_service_runtime.py` 已从约 1368 行降到 756 行，并拆出 relationship/conversation 主题文件。
- `test_service_isolated.py` 已从约 1155 行降到 322 行，并拆出 prepare_intents 主题文件。
- 三个长测试文件已完成第一轮按 behavior 主题拆分；后续可以继续细分 governance/memory 主题，但当前最长单文件已低于 1000 行。
- 前端页面级测试已开始补充首页用户流，覆盖初始运行列表、运行状态展示、场景名称展示、进入世界导航，以及后端不可达时的错误提示和空状态。
- Phaser scene sync 行为断言已补充，覆盖 location / agent / move trail / bubble 节点创建、坐标更新、点击事件、无效引用跳过和 stale 节点清理。
- 世界页页面级测试已补充，覆盖 world snapshot 渲染、Phaser / SVG 视图切换、location / agent 选择流和后端不可达错误态。
- 前端 Next.js production build 已通过；项目标准版本以仓库根目录 `.nvmrc` 的 Node 24.3.0 为准。
- 前端 app 级测试 helper 已抽出到 `frontend/test-utils/app/`，复用 `ApiResult` helper、run/world/scenario fixture 和 provider render wrapper。
- Timeline 页面级测试已补充，覆盖初始事件回放渲染、事件/角色/时间步筛选请求和后端不可达错误态。

## 6. Done 定义

本轮 persistence 重构完成的判断标准：

- tick 核心写入路径有明确单一事务边界。
- repository 不再强迫复杂调用方接受内部 commit。
- scenario updater 不再意外破坏外层 rollback。
- day boundary 失败语义被测试锁定。
- 后端全量测试无事务相关 warning 或 flaky 行为。
- 文档能说明下一位维护者应该在哪里继续拆分。
