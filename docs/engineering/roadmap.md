# Engineering Roadmap

本文档只保留进行中与规划中的工程路线。已完成的工作统一记录到 [../CHANGELOG.md](../CHANGELOG.md)；tick persistence 原子性、`run_tick` 拆分、day boundary 写入语义、scenario updater 事务规范、测试质量清理、世界舞台像素化首轮改造与维护性审计治理结果均已归档在该文件的 Unreleased 段。

## 1. 当前阶段

Phase 7（Jev 决策后端）已于 2026-09-26 暂缓：设计文档与本地实测已完成，但成本/延迟尚未成为实际瓶颈，优先级后移。重启条件见 §2。

当前焦点：**Phase 8 心智模型情感层**，首轮完成（M1–M3 含三轮基线对照与调参；情绪系统健康、行为分布层效应未证实），设计文档见 [product/FEATURE_MENTAL_STATE.md](../product/FEATURE_MENTAL_STATE.md)，实验结果见 [operations/MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md)（暴露并修复 3 个存量 bug；动力学经离线回放校准为目标逼近式）。

2026-09-27 收敛决策：Phase 6 遗留的 Godot 线定案——**保留为 labs 隔离实验并冻结**，像素 voxel 舞台是主观察面（[GODOT_3D_CLIENT_SPIKE.md](GODOT_3D_CLIENT_SPIKE.md)）；[CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md) 已更新至 cognition 包拆分与心智层现状。

当前基线：

- 后端全量测试通过：`819 passed, 6 skipped`。
- 前端全量测试最近通过：`59 suites / 287 tests passed`。
- 前端全量测试最近通过：`57 suites / 280 tests passed`。
- 后端全量测试无 coroutine `RuntimeWarning` summary。

## 2. Roadmap

### Phase 7: 认知分层（Jev System One 决策后端）

状态：**暂缓（2026-09-26）**。设计文档（[product/FEATURE_JEV_COGNITION.md](../product/FEATURE_JEV_COGNITION.md)）与本地端点实测（[operations/JEV_LOCAL_DEPLOYMENT.md](../operations/JEV_LOCAL_DEPLOYMENT.md)）已完成，随时可按 M1–M4 重启。

重启条件（满足其一）：

- reactor 的 LLM 成本/延迟成为实际瓶颈（居民规模 × run 时长超出预算或官方 API 限速 1,200 req/min）。
- 获得 GPU 资源，可自托管 kev / JevK5 做质量/成本 A/B。
- 需要数据不出域或去供应商依赖。

### Phase 8: 心智模型情感层（Mental State Phase 1.1）

状态：已立项（设计文档：[product/FEATURE_MENTAL_STATE.md](../product/FEATURE_MENTAL_STATE.md)）。

背景：

- 居民行为目前只有外部输入（制度、关系、记忆、治理关注度），没有内部心理状态；楚门觉醒弧线靠 `subject_alert` 阈值打分驱动，缺信念模型支撑。
- [world_design/MENTAL_STATE_MODEL.md](world_design/MENTAL_STATE_MODEL.md) 已定义情感/需求/认知三层结构，第一阶段只做情感层。
- 情绪更新是确定性代码（事件 → 增量规则表），与 cognition backend 无关，Jev 暂缓不影响本阶段。

目标：

- `Agent.status["mental_state"]["emotions"]` 结构化存储（4 基础情绪 + 唤醒度，valence/dominant 派生不存储）。
- tick 内事件驱动更新，走 subject_alert 同一条 scenario state updater 事务链（两条 tick 路径都挂载），随 tick 事务原子持久化。
- 派生摘要注入 reactor / planner / reflector 决策上下文；日界反思 mood 与快层对账。
- 前端 agent 详情页心智卡 + run_quality 情绪轨迹指标。

阶段（M1–M3 详见特性文档）：

- M1：状态与更新链——数据结构、`apply/persist_mental_state`、两条 tick 路径挂载、衰减、回滚测试。（已完成，`feat(sim): add mental state emotions update chain`）
- M2：上下文注入——`self_mental_state` 派生摘要、prompt 提示段、system.md 认知规则、日界对账。（已完成，纯函数收敛到 `app/sim/mental_state` 叶子模块以避免 sim ↔ scenario 循环导入）
- M3：可见与评估——前端心智卡、memory emotional_valence 透出、run_quality 情绪指标、基线对照。（已完成：`agents/mental-states` 批量端点 + run_quality `mental_state` 指标 + 心智卡 + 基线对照 run，见 [operations/MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md)）

准入与约束：

- mental_state 写入只 flush 不 commit，commit 归属 tick 事务（inline）或写事务（isolated）；回滚测试对齐 `test_tick_event_writer.py` 既有约定。
- 不新增迁移与外部依赖；`Agent.status` 键名避开已占用键（energy / suspicion_score / governance_attention_score / warning_count / observation_count）。
- 需求层、认知层、楚门怀疑信念化后置，本阶段不触碰。

背景：

- 当前 reactor 每 tick 每居民走一次完整 LLM 调用，成本与延迟限制居民规模与 run 时长。
- Jev（TypeSafe AI 的 System One 决策模型）返回类型化决策（Choice / Score / Noul + 置信度），不生成文本。
- 与现有 reactor / planner / reflector 的双过程划分天然对应：reactor 归 Jev，生成性工作（台词、计划、反思）归 LLM。
- 2026-09-26 本机（36 核 CPU、无可用 GPU）实测本地 laya 端点：单请求 P50 约 3s、串行吞吐约 0.33 req/s。本地端点定位为 M2 低频试点与开发调试，M3 性能基线走官方 API（见 [product/FEATURE_JEV_COGNITION.md](../product/FEATURE_JEV_COGNITION.md) §8、[operations/JEV_LOCAL_DEPLOYMENT.md](../operations/JEV_LOCAL_DEPLOYMENT.md)）。

目标：

- 新增 `jev` cognition backend，与 claude_sdk / langgraph / heuristic 并列，默认 backend 不变。
- 试点先行：导演观察者怀疑/连续性判断（低频、只读、可回落），先验证模型质量。
- reactor 决策走 Jev，行为质量与成本用 run_quality + LlmCall 遥测做 A/B 验证。
- 后续置信度路由：低置信决策升级 LLM；超 20 居民分片错峰。

阶段（详见特性文档 M1–M4）：

- M1：`cognition/jev/` client + registry / settings 接线，无行为变化。
- M2：导演观察者 Jev 评估试点，env 开关 + 规则版回落。
- M3：`JevAgentBackend` reactor + 台词策略 + A/B run 验收。
- M4：置信度路由 + 居民分片错峰。

准入与约束：

- 本阶段不新增持久化写入路径，决策层只读，写入仍走既有 tick persistence 事务。
- 每个新增外部调用必须保留失败回落（Jev 异常 → 规则版 / fallback intent），回落路径需有测试。
- state 序列化统一英文；计数、算术、时间与经济判断留在代码侧，不依赖模型。

### 未排期候选（Phase 6 遗留）

- 像素精灵升级为 MMX 管线生成的手绘风帧（当前为程序稿），或补 4 方向精灵。
- 建筑立面细节（招牌、窗台灯串）与更多街道家具密度。
- 天气表现（雨、云影）与昼夜过渡的像素化氛围。
- 像素硬边 UI 语言扩展到舞台以外的控制台页面。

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

P1:

- 评审心智模型 Phase 1.2 需求层的落地范围（[MENTAL_STATE_MODEL.md](world_design/MENTAL_STATE_MODEL.md) Phase 1.2）。
- 继续观察 day boundary 是否需要独立重试任务。

P2:

- 逐居民情绪-动作关联指标：聚合熵对照已证实太钝（v3 每档 2 组显示行为分布差异在方差内），run_quality 需要逐居民相关性分析才能判断"情绪→行为"耦合。

P2:

- 将已归档阶段的工程经验沉淀到贡献指南或开发文档。
- 前端按第 5 节测试边界继续补关键页面级用户流测试（run 概览页、agent 详情页尚未覆盖）。

## 5. 工程约定（从已归档阶段沉淀）

- 新增写入路径以事务回归测试为准入条件。
- 新增 scenario updater 继续遵守 no-commit / persist 独立入口拆分；新增 seed 策略补失败回滚测试。
- 长文件治理：新增功能沿用 helper / 主题文件边界；行为主题测试文件超过约 1000 行时按主题拆分。
- 默认后端测试命令排除 `integration`；真实 SDK / PostgreSQL 测试使用 `make backend-integration-test`。

前端测试边界：

- 页面级用户流测试放在 `frontend/app/__tests__/`，优先覆盖 route entry、provider 数据流、URL 状态变化和用户可见结果；复杂渲染 runtime 可用轻量 mock，避免测试耦合 canvas / Phaser 生命周期。
- 普通 React 组件测试放在就近 `frontend/components/__tests__/`，覆盖 props、可访问操作、空态、错误态和业务分支。
- Phaser 测试按 helper 边界拆在 `frontend/components/phaser/__tests__/`。
- 新增 UI 或可视化逻辑时，优先补"用户能看到或触发的结果"；只有纯计算、Phaser 节点同步、纹理生成这类无法经 DOM 稳定验证的逻辑，才落到 helper 单元测试。

## 6. Done 定义（当前轮）

Phase 7 完成的判断标准：

- M1：`cognition/jev/` client 与 registry / settings 接线完成，默认 backend 不变，fake transport 单测覆盖，无行为变化。
- M2：导演观察者 Jev 评估试点可用 env 开关启用，Jev 失败回落规则版有测试，并产出与规则版的分歧率数据。
- M3：reactor 走 Jev 的 A/B run 完成验收——action-type entropy 不低于 heuristic、相对 claude_sdk 基线下降不超过 15%、成本与延迟达标（门槛见特性文档 §1 / §6）。
- M4：置信度路由与分片错峰上线，路由比例可经遥测观测。
- 全程不新增持久化写入路径；每个新增外部调用保留失败回落并有测试。
