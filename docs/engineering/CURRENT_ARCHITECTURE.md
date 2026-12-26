# Truman World 当前架构设计

- 类型：`engineering`
- 状态：`active`
- 负责人：`repo`
- 基线日期：`2026-09-27`

> 本文记录系统边界。2026-12-27 补充智能体与 UE 联调基线。分阶段实现和对照实验见[智能体架构与实验记录](AGENT_WORLD_ARCHITECTURE.md)，剩余工作见[工程路线图](roadmap.md)。

## 1. 系统定位

当前系统是一个面向实验与观测的 AI 社会模拟系统：

- 可持续运行的 AI 小镇仿真器
- 带导演层观察、干预和统计面板的控制台
- 带 scenario 抽象的多题材雏形
- 带运行恢复、timeline、世界健康度、治理留痕、LLM 调用统计的实验系统

> 历史设计文档见 [../references/](../references/)

## 2. 当前后端结构

当前后端模块：

```text
backend/app/
├── api/           # HTTP 路由、查询、控制接口
├── sim/           # tick 编排、world state、调度与持久化主流程、mental_state 纯函数
├── cognition/     # 认知后端抽象：claude_sdk / langgraph / heuristic，registry 按 env 选择
├── agent/         # Agent runtime、prompt 拼装、记忆缓存与工作记忆
├── store/         # SQLAlchemy models、repository、持久化
├── scenario/      # 题材抽象层（bundle_world / open_world）
├── director/      # 观察、策略、计划、干预记忆
├── evaluation/    # run quality 报告与 API 采集
├── experiments/   # 隔离检查点、意图回放、指标对照与候选参数审核
├── infra/         # settings、logging、db
└── protocol/      # 协议定义
```

核心关系：

- `sim` 负责仿真主流程与 tick 编排
- `cognition` 负责认知后端的选择与调用（原 `agent` 内的 provider 层已拆出）
- `agent` 负责认知编排：runtime 门面、prompt 渲染、记忆缓存与工作记忆
- `director` 负责观察、计划、干预策略
- `scenario` 负责题材特定规则和上下文注入（含 subject_alert 与 mental_state 的 state updater）
- `store` 负责状态持久化

### 2.1 居民决策与三维表现

启发式居民依据本人可见的对象、记忆和需求选择行动。默认策略 K 启用多对象选择、关系维护与自主拜访，保留主要对象优先转述和固定重复窗口。精细时间衰减与全部转述统一评分仅供实验。策略候选通过短期筛选后仍需人工审核，离线实验不自动修改线上配置。

仿真裁决并持久化世界状态。UE 桥接读取公开快照，按运行、请求、步数和居民 ID 追踪投影、应用与确认。UE 负责移动、候位、落座和动画过渡，本地避让不回写位置。导演操作通过授权接口提交，依据回执和后续世界状态分别判断受理与生效。私有信念、评分与实验诊断留在后端。

## 3. 当前前端定位

UE 是[三维演示与交互入口](../operations/TOWN_DEMO.md)，Web 导演控制台负责运行管理、回放和观测。两端共享后端世界状态。以下为 Web 功能。

- run 列表与控制
- 世界舞台：像素风 voxel 舞台（`frontend/components/voxel/`，低分辨率渲染 + 有序抖动 + 像素精灵）是**主观察面**；SVG TownMap 为次级视图
- 时间线与故事流查看
- agent 详情、关系、记忆查看（含心智状态卡）
- director interventions 查看与注入
- 世界健康度、活动分布、统计信息面板
- 已具备部分治理运营入口，但 cases / restrictions / economic summary 的前端整合仍未完成
- Godot 具身客户端（`/labs/godot-world`）已冻结为 labs 隔离实验，不在主路径（见 [GODOT_3D_CLIENT_SPIKE.md](GODOT_3D_CLIENT_SPIKE.md)）

## 4. 当前已落地的关键能力

- Run 创建、启动、暂停、恢复
- 自动 tick 调度
- timeline / world snapshot / agent detail 查询
- director manual injection
- director automatic planning
- subject alert / continuity risk 观测
- director memories 持久化
- world rules summary / rule feedback / governance feedback 暴露
- governance records / cases / restrictions API
- agent economic summary API
- LLM token 与成本统计
- scenario_type 持久化与按题材运行
- 事件增量查询（since_tick 参数，节省 99% 带宽）
- 结构化心智状态情感层：`Agent.status.mental_state.emotions`（4 基础情绪 + 唤醒度）tick 事务内事件驱动更新、衰减与日界反思对账，派生摘要注入 reactor / planner / reflector 决策上下文（[product/FEATURE_MENTAL_STATE.md](../product/FEATURE_MENTAL_STATE.md)）
- run quality 评估：动作多样性、导演有效性、主体告警、记忆与情绪轨迹指标（CLI + `agents/mental-states` 批量端点）

## 5. 后端运行与持久化边界

当前后端 tick 主路径已经拆成三个层次：

```text
SimulationService.run_tick
├── 读取 run / world
├── day boundary planner（tick 决策前，独立外围任务）
├── TickOrchestrator.execute_tick
├── PersistenceManager.persist_tick_results
│   ├── 更新人物位置、活动与目标
│   ├── RunRepository.set_tick
│   └── 写入事件、提案、治理、市场、经济、记忆和关系
├── Scenario.update_state_from_events
├── 持久化导演计划和指令结果
└── day boundary reflector（tick 写入后，独立外围任务；反思 mood 对快层情绪对账）
```

### 5.1 Tick 写入事务

手动路径由 `SimulationService.run_tick` 管理提交与回滚，调度路径由 `IsolatedTickRunner` 管理写入事务。两条路径共用 `PersistenceManager.persist_tick_results`。

同一事务内完成：

- agent location 更新
- run current_tick 更新
- event 写入
- event-derived memory 写入
- relationship 写入
- scenario state update（subject_alert 与 mental_state 情绪更新都在这条链上，flush 不 commit）

失败语义：

- event writer 失败时，run tick 和 agent location 一起回滚。
- agent location 写入失败时，不会继续写 event。
- scenario state update 失败时，event / memory / relationship 一起回滚。
- coordinator 复用已有事务，不会提前 commit 外部 pending change。

### 5.2 Repository 分层约定

repository 方法按提交语义分层：

- `create*` / `update*`：面向简单调用场景，可以自行 commit。
- `add*` / `set*` / `*_no_commit`：面向上层组合事务，只 flush，不 commit。

跨多个 repository 或跨 scenario updater 的写入，必须由上层 coordinator / service / use-case 明确持有事务。

### 5.3 Day Boundary 写入语义

day boundary 不并入 tick event 主事务。当前约定：

- planner / reflector 是 tick 外围任务，失败不回滚已经完成的 tick event。
- day boundary 自身的主业务写入必须保持原子性。
- morning planner 的 `Agent.current_plan` 与 `daily_plan` memory 同事务。
- evening reflector 的 `daily_reflection` memory 与 memory promotion 同事务。
- `LlmCall` telemetry 是 best-effort，写入失败只记录 warning，不回滚主业务。

### 5.4 Scenario State 与 Seed

scenario state updater 默认不拥有 commit。

当前 `bundle_world` 约定：

- `BundleWorldStateUpdater.apply_subject_alert()` / `apply_mental_state()` 只 flush，不 commit。
- `BundleWorldStateUpdater.persist_subject_alert()` / `persist_mental_state()` 是独立提交入口。
- `BundleWorldScenario.update_state_from_events()` 使用 no-commit 入口，由 tick writer / coordinator 控制事务。
- mental_state 的事件增量规则、衰减与派生摘要是 `app/sim/mental_state` 的纯函数，scenario 更新链与 sim 上下文注入共用。

seed 是独立入口，可以在成功结束时 commit；当前已有测试覆盖 bundle seed / open world seed 在最终 commit 失败时不会留下半初始化数据。

## 6. 当前已知设计张力

当前实现大体可用，但仍存在一些需要后续收敛的点：

- API 和前端暴露了不少内部运行与观测细节
- 测试主链路仍以 SQLite 为主，和生产 PostgreSQL 有差距
- 心智模型情感层（Phase 1.1）已落地；需求层与认知层（含楚门怀疑信念化）尚未实现（[MENTAL_STATE_MODEL.md](world_design/MENTAL_STATE_MODEL.md) Phase 1.2 / Phase 2）
- 情感层增量规则表为保守初值，基线对照 run 尚未执行，参数未标定
- 后端治理/经济能力比前端运营视图走得更快，产品闭环仍需补齐
- day boundary 当前仍是 inline 外围任务；如果后续需要更强可恢复性，可以演进为独立可重试任务

这部分不影响把系统描述为“当前实现”，但说明它仍处于快速演进阶段。

补充说明：

- `bundle_world` 是当前默认的 bundle-driven 运行时实现
- `narrative_world` 现在只表示默认场景 bundle id，不再是后端实现目录
- 仓库中仍可见的 `TrumanWorld` 文案，当前主要属于品牌层、默认场景内容层或历史文档层，而不再是运行时主路径耦合

### 场景与技能配置

- `scenario.yml` 的 adapter 选择场景实现。semantics 中的 subject_role、support_roles、alert_metric 决定主体、支援角色和告警字段。场景级 capabilities 控制导演、告警跟踪等能力。
- `agents/<id>/agent.yml` 声明 world_role、occupation、workplace、motivation。缺省角色为 resident。初始地点和目标写在 initial.yml 的 spawn，状态写在 status，当日计划写在 plan。
- 每人可声明一项工作技能，如 `skills: [barista]`，以及 `skill_references: [menu]`。说明位于人物目录下的 `skills/barista/SKILL.md`，引用位于同目录的 menu.md。只有工作目标、职业、工作地点和人物实例全部匹配时才授予技能。人物的工作描述用作摘要。
- `world.yml` 的 occupation_names、location_id_map 负责名称与场景位置映射。人物、角色和地点均由当前 Run 归档解析。新增职业时可参照[技能授权测试](../../backend/tests/agent/test_decision_tools.py)中的图书馆示例。
- 启动与恢复要求完整快照。配置变更用新世界验证，已冻结世界继续使用各自的文件。缺少快照时请恢复原归档或新建世界。

## 7. 阅读顺序建议

如果你是第一次进入项目，建议按这个顺序看：

1. [../engineering/DEVELOPMENT.md](../engineering/DEVELOPMENT.md)
2. [CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md)
3. [智能体与世界架构](AGENT_WORLD_ARCHITECTURE.md)
4. [roadmap.md](roadmap.md)
5. [../engineering/world_design/IMPLEMENTATION_ROADMAP.md](../engineering/world_design/IMPLEMENTATION_ROADMAP.md)
6. [../product/BACKLOG.md](../product/BACKLOG.md)
7. [../references/SCENARIOS.md](../references/SCENARIOS.md)
