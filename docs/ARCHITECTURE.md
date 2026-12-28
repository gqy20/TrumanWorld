# 系统架构

Python 后端裁决行动并保存世界状态。Web 负责管理运行和回放，UE 订阅公开快照并呈现动作。两个客户端都通过 FastAPI 提交导演指令。

[居民决策](engineering/AGENT_WORLD_ARCHITECTURE.md) · [世界规则](engineering/WORLD_RULE_SYSTEM.md) · [跨端数据契约](../contracts/README.md) · [UE 接入](engineering/UNREAL_AUTOMATION.md)

## 后端模块

| `backend/app/` | 职责 |
|---|---|
| `api/`、`protocol/` | HTTP 路由、请求与响应结构 |
| `sim/`、`store/` | 推进模拟、事务写入、数据库模型和查询 |
| `agent/`、`cognition/` | 组装记忆与决策上下文，调用 heuristic、LangGraph 或 Claude SDK |
| `scenario/`、`director/` | 场景规则、告警、导演观察与干预 |
| `experiments/`、`evaluation/` | 隔离实验、回放对照、参数审核与运行质量 |
| `infra/` | 配置、日志、数据库连接 |

## 从决策到画面

1. **选择行动**　启发式策略 K 在可见居民中选择互动对象，结合关系维护需求和本人记忆决定是否拜访。主要对象优先转述消息，重复行为采用固定窗口。时间衰减与统一转述评分仅用于[离线实验](engineering/AGENT_WORLD_ARCHITECTURE.md)。
2. **更新世界**　仿真裁决后写入位置、事件、记忆和关系。`Agent.status.mental_state` 中的[情绪](product/FEATURE_MENTAL_STATE.md)和[需求](product/FEATURE_NEEDS.md)随事件和时间更新，摘要进入后续决策。
3. **呈现动作**　UE 按运行 ID、请求号、步数和居民 ID 将公开快照与动作对齐。候位、避让和落座由 UE 表现，本地偏移不回写后端。私有信念和评分不进入画面。
4. **核对干预**　[导演接口](engineering/DIRECTOR_CONTROL_PLANE.md)的回执表示请求是否获受理。停业、停电等效果要在后续世界快照中确认。

## 查询与观测

Web 支持创建、启动、暂停和恢复运行，查询人物、地点和时间线。事件可按 [`since_tick` 增量读取](engineering/EVENTS_INCREMENTAL_QUERY.md)。[运行质量报告](operations/RUN_QUALITY.md)汇总动作多样性、导演效果、告警、记忆与情绪轨迹。

治理记录、案件、限制和经济摘要已有后端接口，Web 尚未覆盖全部操作。Godot 保留在 `/labs/godot-world`，已冻结。

## 一步模拟的写入顺序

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

### Tick 写入事务

手动路径由 `SimulationService.run_tick` 管理提交与回滚，调度路径由 `IsolatedTickRunner` 管理写入事务。两条路径共用 `PersistenceManager.persist_tick_results`。

位置、步数、事件、事件衍生记忆、关系与场景更新共用一个事务。位置写入失败时停止写事件，事件或场景更新失败时整步回滚。复用外部事务时不提前提交调用者的待写数据。

### Repository 分层约定

- `create*` / `update*`：面向简单调用场景，可以自行 commit。
- `add*` / `set*` / `*_no_commit`：面向上层组合事务，只 flush，不 commit。

跨多个 repository 或跨 scenario updater 的写入，必须由上层 coordinator / service / use-case 明确持有事务。

### Day Boundary 写入语义

日界任务独立于 tick 事务。

- planner / reflector 是 tick 外围任务，失败不回滚已经完成的 tick event。
- day boundary 自身的主业务写入必须保持原子性。
- morning planner 的 `Agent.current_plan` 与 `daily_plan` memory 同事务。
- evening reflector 的 `daily_reflection` memory 与 memory promotion 同事务。
- `LlmCall` telemetry 是 best-effort，写入失败只记录 warning，不回滚主业务。

### Scenario State 与 Seed

- `BundleWorldStateUpdater.apply_subject_alert()` / `apply_mental_state()` 只 flush，不 commit。
- `BundleWorldStateUpdater.persist_subject_alert()` / `persist_mental_state()` 是独立提交入口。
- `BundleWorldScenario.update_state_from_events()` 使用 no-commit 入口，由 tick writer / coordinator 控制事务。
- mental_state 的事件增量规则、衰减与派生摘要是 `app/sim/mental_state` 的纯函数，scenario 更新链与 sim 上下文注入共用。

seed 是独立入口，可以在成功结束时 commit；当前已有测试覆盖 bundle seed / open world seed 在最终 commit 失败时不会留下半初始化数据。

## 场景与存档

`narrative_world` 是默认场景 ID，`bundle_world` 是加载它的运行时实现。SQLite 用于本地隔离测试，PostgreSQL 的锁竞争与事务行为需要单独验证。

### 场景与技能配置

- `scenario.yml` 的 adapter 选择场景实现。semantics 中的 subject_role、support_roles、alert_metric 决定主体、支援角色和告警字段。场景级 capabilities 控制导演、告警跟踪等能力。
- `agents/<id>/agent.yml` 声明 world_role、occupation、workplace、motivation。缺省角色为 resident。初始地点和目标写在 initial.yml 的 spawn，状态写在 status，当日计划写在 plan。
- 每人可声明一项工作技能，如 `skills: [barista]`，以及 `skill_references: [menu]`。说明位于人物目录下的 `skills/barista/SKILL.md`，引用位于同目录的 menu.md。只有工作目标、职业、工作地点和人物实例全部匹配时才授予技能。人物的工作描述用作摘要。
- `world.yml` 的 occupation_names、location_id_map 负责名称与场景位置映射。人物、角色和地点均由当前 Run 归档解析。新增职业时可参照[技能授权测试](../backend/tests/agent/test_decision_tools.py)中的图书馆示例。
- 启动与恢复要求完整快照。配置变更用新世界验证，已冻结世界继续使用各自的文件。缺少快照时请恢复原归档或新建世界。
