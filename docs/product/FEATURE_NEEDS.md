# 结构化心智状态：需求层（Mental State Phase 1.2）

状态：N1/N2 已落地（2026-10-06）；N3 待实施（建议在经济 M2 后合并执行对照 run）。模型设计见 [MENTAL_STATE_MODEL.md](../engineering/world_design/MENTAL_STATE_MODEL.md) §3.3，评审记录见 §10。

## 1. 目标

在情感层（Phase 1.1，已完成）之上落地**需求层**：居民行为不再只由外部事件和即时情绪驱动，而是有持续的内在匮乏与满足循环，第二期做四件事：

1. 统一的 `mental_state.needs`（5 维马斯洛结构，满足度 [0,1]，dominant need 派生不存储）。
2. 慢衰减 + 事件满足的确定性更新链，衰减率受经济事实调制（food_security / housing_security / 现金缓冲），随 tick 事务原子持久化。
3. `dominant_need` 与匮乏摘要注入 reactor / planner 决策上下文（模型文档 §6 已预留该字段），让需求成为行为优先级输入。
4. 前端心智卡扩展需求条，run_quality 增加需求指标，基线对照验证行为效应。

需求层同时是经济系统 Phase 9 M2（资产与市场）的**动机侧前置**：买房 / 消费 / 存钱这些经济动作的意义来自"安全需求匮乏""生理需求驱动"，没有需求层，M2 的交易行为缺少内在动机上下文。

非目标（明确排除，见 §7）：需求 → 行为硬编码映射、self_actualization 事件规则（无事件源）、日界需求对账回写、群体需求、认知层（Phase 2）。

验收口径（N3 完成时校准）：

- 低 food_security 居民的 physiological 衰减显著快于高 food_security 居民（调制生效，确定性可测）。
- dominant_need 进入决策上下文，heuristic 后端可跑，与 cognition backend 无关。
- 需求写入失败时与 events / emotions / memories 一起回滚，不留半更新状态。
- 对照 run 中需求匮乏与行为分布的关联可解释（如生理匮乏 → rest 占比上升），沿用 emotion_action 指标范式。

## 2. 背景：现状与差距

- 模型文档 §3.3 定义了 NeedState 5 维结构与"需求 → 行为"映射表，§7.3 将 Phase 1.2 排为情感层之后的 2 周阶段；`mental_state_summary.dominant_need` 字段在 §6 已预留但无数据来源。
- 情感层已验证完整落地范式（[FEATURE_MENTAL_STATE.md](FEATURE_MENTAL_STATE.md)）：`app/sim/mental_state` 叶子模块纯函数、`Agent.status["mental_state"]` JSON 存储（零迁移）、scenario state updater `apply_*` no-commit 事务链、两条 tick 路径挂载、`capabilities` 门控、离线回放校准（`backend/scripts/mental_state_replay.py`）、run_quality 指标与基线对照方法。需求层全部复用。
- 情感层的核心教训直接适用：**线性事件增量累积必然饱和**（稳态 ≈ 输入率/(1−衰减)，实验 v2 实证），需求层动力学必须天然有界。
- 经济事实已可读：经济 M1 落地后 `AgentEconomicState` 有 `cash_cents`（整数分）、`food_security`、`housing_security`、`employment_status`，且与心智层同在 tick 事务内可查（同一 session）。
- 当前行为决策只有情绪快层（半衰期 3-4 tick）：居民"饿不饿、缺不缺安全感"没有持续性状态，rest / work 的选择缺少内在驱动，planner 的日计划不反映长期匮乏。

## 3. 总体思路：慢层需求模型

```text
快层（已落地）：emotions，事件驱动目标逼近，半衰期 3-4 tick，"即时反应"
    Agent.status["mental_state"]["emotions"]
慢层（本特性）：needs，每 tick 慢衰减 + 事件/经济事实满足，半衰期以游戏日计，"持续匮乏"
    Agent.status["mental_state"]["needs"]
    │ derive_mental_state_summary 统一派生：mood_label + dominant_need + 匮乏摘要
    ▼
reactor / planner 决策上下文（self_mental_state 扩展，无新字段）
```

- 需求更新是**确定性代码**（衰减率表 + 事件满足表 + 经济调制系数），不是 LLM 调用；三种 cognition backend 行为一致。
- 与情感层的方向差异：情感"事件推高、衰减回基线"，需求"**衰减制造匮乏、事件补充满足**"——匮乏是常态驱动力，这正是行为优先级的来源。
- 5 维结构一次定型（避免后续迁移），但 v1 事件规则只覆盖有事件源的 4 维；self_actualization 结构占位、只做衰减（当前动作面 move/talk/work/rest 无探索/创造事件源，规则待认知层或动作扩展后补）。

## 4. 接入设计

### 4.1 数据结构（NeedState 简化版）

```jsonc
// Agent.status["mental_state"] 新增 needs 子对象（沿用 JSON 列，零迁移）
{
  "mental_state": {
    "emotions": { /* 既有，不动 */ },
    "needs": {
      "physiological": 0.72,      // [0,1] 满足度，越低越匮乏
      "safety": 0.65,
      "belonging": 0.58,
      "esteem": 0.61,
      "self_actualization": 0.50  // v1 占位：只衰减，无事件满足源
    },
    "last_change": { /* 既有 emotions 的，不动 */ }
  }
}
```

- `dominant_need` **派生不存储**（单一事实源）：`argmin(5 维满足度)`；并列时按马斯洛层次取低层（physiological > safety > belonging > esteem > self_actualization），排序保证确定性。
- 全部值 clamp [0,1]、保留 4 位小数（与 emotions 约定一致）。
- 初始值：seed 默认各维 0.7（中等满足、有衰减空间）；`agents/<name>/initial.yml` 可选 `mental_state.needs` 块覆盖（沿用情感层 seeding 流程）。

### 4.2 动力学：慢衰减 + 有界满足

**衰减（每 tick，所有居民）**：

```text
V' = V − d × m        # d = 维度基础衰减率；m = 经济调制系数（§4.3），m ≥ 1
```

半衰期以游戏日计（1 tick ≈ 1 小时口径，与情感层注释一致）：physiological ≈ 0.5-1 天、safety / belonging ≈ 1-2 天、esteem ≈ 2-3 天、self_actualization ≈ 3 天。基础衰减率具体数值经离线回放校准（扩展 `mental_state_replay.py`），评审不锁死。

**事件满足（有界逼近，直接沿用情感层目标逼近式避免饱和）**：

```text
V' = V + α × (1.0 − V)     # α = 满足强度系数，上界 1.0 天然有界
```

| 事件 | 满足维度与强度（α，校准初值） |
|------|------|
| rest | physiological 0.3 |
| work（完成） | esteem 0.15 |
| talk / speech（主动社交） | belonging 0.25 |
| listen（被动倾听） | belonging 0.1 |
| `*_rejected` | belonging −0.15（匮乏加深，clamp 下界 0） |
| governance_warn | safety −0.2, esteem −0.1 |
| director 事件 | safety −0.1 |

- 事件分类复用情感层 `classify_mental_state_trigger` 的触发类别（social/listen/rejected/governance_warn/director/work/rest/move），**不新建事件分类器**；move 不影响需求。
- 同一 tick 多事件按事件顺序逐次应用（参与人排序保证确定性，与情感层一致）。
- 每 tick 每维度满足增量设上限（如单 tick 累计 α ≤ 0.5），防止事件风暴瞬间顶满。

### 4.3 经济事实调制（与经济层的读接口）

需求衰减率被经济状态调制——**只读** `AgentEconomicState`，不写任何经济数据：

| 经济事实 | 调制 |
|------|------|
| food_security < 0.5 | physiological 衰减 ×(2 − food_security)（越低越快，×1.5-×2） |
| housing_security < 0.5 或无 home | safety 衰减 ×1.5 |
| cash_cents < 单 tick 生活成本 × 10（约 1 天生存线） | safety 衰减 ×1.3（可与住房调制叠乘，封顶 ×2） |
| employment_status = suspended | esteem 衰减 ×1.5 |

实现：`apply_mental_state` 内批量查询本 run 全部 `AgentEconomicState`（单次查询，禁逐 agent 查），调制系数为纯函数（进 `app/sim/mental_state` 叶子模块）。经济状态缺失（旧 run / economy-off）时 m = 1，需求层独立可跑。

**反向接口（需求 → 经济行为）**：不做任何硬编码。dominant_need 经决策上下文注入（§4.4），LLM 自行把"安全需求匮乏 + 市场有房在售"连成买房决策——经济 M2 的 `market_summary` 注入与本特性的 `dominant_need` 注入在同一个上下文里会合，动机链自动成立。

### 4.4 决策上下文注入

沿情感层三层模式，**不新增上下文字段**：

1. **零成本自动层**：`needs` 在 `mental_state` 子对象内，随 `self_status` 自动可见（现状）。
2. **派生摘要层**：`derive_mental_state_summary` 扩展输出 `dominant_need`（名称 + 满足度）与 `need_pressure`（最低维是否 < 0.35 匮乏线的一行描述），合并进既有 `self_mental_state` 摘要；planner / reflector 基础上下文同步。摘要仍限一行 + 小结构（防 prompt 膨胀）。
3. **提示词层**：`_render_decision_context_hints` 的"当前心理状态"提示段扩展一句需求匮乏说明；`system.md` 认知规则补一条：持续需求匮乏影响行为优先级（与情感条款并列）。

**不做日界对账回写**：情感层的 mood 对账是"反思锚定快层"，需求是慢层、自身衰减即节律，reflector 只读需求摘要、不回写（避免双头驱动打架）。

### 4.5 门控与挂载

- 更新链**并入既有 `apply_mental_state`**（同一 scenario state updater、同一次事件流扫描、同一 flush），纯函数分开（`advance_needs` 与 `advance_emotions` 并列于叶子模块）；两条 tick 路径（inline / isolated）自动继承挂载，无新挂载点。
- 能力门控：scenario yml `capabilities.needs`（默认开启，参照 `mental_state` 的 runtime_config 机制）；`needs` 关闭时 `apply_mental_state` 只推进 emotions，`mental_state.needs` 不写入。门控独立于 `mental_state`，支持"只开情感"的对照 run。

### 4.6 前端与 API

- API 零改动起步：`Agent.status` 原样透传，`needs` 自动可见；`agents/mental-states` 批量端点已返回完整 mental_state。
- 前端心智卡（`AgentSignalsPanel`）扩展需求条：5 维横向条 + dominant_need 标签，`MentalState` 类型解析补 `needs` 字段；无 needs 的旧 run 显示空态（向后兼容，与情感层同款处理）。

### 4.7 评估

- run_quality 新增 `needs` 指标组：主导需求分布、各维满足度均值轨迹、匮乏线（<0.35）停留时长占比；`emotion_action` 范式扩展为 `need_action` 关联指标（dominant_need × 当 tick 动作类型）。
- 参数校准：扩展 `mental_state_replay.py` 离线回放（衰减率 / α / 调制系数三组参数扫描，目标：一个游戏日内出现可观测匮乏循环、无维度长期贴地或顶满）。
- 基线对照：复刻 [MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md) 方法（同 seed、needs-on/off、每档 ≥2 组）；**建议对照 run 在经济 M2 落地后执行**，一次观察需求 × 市场的组合效应（比单独 needs-on/off 信息量大）。

## 5. 分阶段交付

| 阶段 | 内容 | 行为变化 |
|------|------|----------|
| N1 状态与更新链 | needs 数据结构 + `advance_needs` 纯函数（衰减/满足/经济调制）+ 并入 `apply_mental_state` + seed 覆盖 + `capabilities.needs` 门控 + 回滚测试 | `Agent.status` 多一个子对象；决策不变 |
| N2 上下文注入 | `derive_mental_state_summary` 扩展 dominant_need / need_pressure + prompt 提示段 + system.md 规则 | reactor/planner 上下文可见需求（LLM 后端行为开始受影响） |
| N3 可见与评估 | 前端需求条 + run_quality needs / need_action 指标 + 离线回放校准 + 基线对照（可与经济 M3 并行，对照 run 等 M2 后执行） | 面向用户的完整闭环 |

准入约束（沿用 roadmap 执行节奏与情感层先例）：

- 先写失败测试再实现；回滚测试对齐 `test_tick_effect_rollback.py` 既有约定（needs 加入 emotions 同一条原子链）。
- 不新增独立 commit 点：needs 写入只 flush，commit 归属 tick 事务（inline）或写事务（isolated）。
- 不新增迁移与外部依赖（`Agent.status` JSON 列足够；经济调制只读既有表）。
- 确定性：同事件流 + 同经济状态 → 同 needs 状态，heuristic 后端可跑。
- 提交粒度建议：`feat(sim): add needs decay and satisfaction chain`、`feat(sim): inject dominant need into decision context`、`feat(frontend): show need bars in mental state card`。

规模预估（以情感层实测 ~2,100 行为基准，复用范式打折）：N1 ≈ 500-700 行、N2 ≈ 300-400 行、N3 ≈ 500-700 行，合计 **1,300-1,800 行**（测试占 45-50%）。

## 6. 验收场景

```gherkin
Feature: 居民结构化需求层

  Scenario: 需求随时间产生匮乏
    Given Alice 的 needs 各维基线 0.7
    When 之后 24 个 tick 无满足事件
    Then physiological 按基础衰减率下降，dominant_need 派生为最低维
    And 值域始终在 [0,1]，无负值

  Scenario: 经济事实调制衰减
    Given 两个居民事件流相同
    And Bob 的 food_security = 0.2，Alice 的 food_security = 1.0
    When 同一批 tick 推进
    Then Bob 的 physiological 衰减快于 Alice（调制系数 > 1）
    And 经济状态缺失的居民调制系数为 1（独立可跑）

  Scenario: 满足事件有界逼近
    Given Alice 的 belonging = 0.5
    When 同一 tick 发生 3 次 talk 事件
    Then belonging 向上逼近 1.0 但不超过，且受单 tick 增量上限约束

  Scenario: dominant_need 进入决策上下文
    Given Alice 的 physiological 为最低维且低于匮乏线
    When 构建下一 tick 的 reactor 上下文
    Then self_mental_state 摘要包含 dominant_need = physiological 与匮乏说明
    And heuristic 后端构建的上下文与 LLM 后端一致（确定性）

  Scenario: 需求更新随 tick 事务原子回滚
    Given 一个正在执行的 tick
    When needs 更新前的 memories 写入失败
    Then events / emotions / needs 一起回滚，Agent.status 无半更新痕迹

  Scenario: 门控关闭时零写入
    Given scenario capabilities.needs = false
    When 推进 tick
    Then mental_state.needs 不存在，emotions 照常更新

  Scenario: 前端可见
    Given 一个运行中的 run
    When 打开 Alice 的 agent 详情页
    Then 心智卡显示 5 维需求条与 dominant_need 标签
    And 无 needs 的旧 run 显示空态不报错
```

## 7. 兼容边界

- **不做需求 → 行为硬编码**：模型文档 §3.3.2 的映射表（physiological↓ → 寻找食物）是 LLM 决策的语义提示（进 prompt），不是代码强制的动作改写；行为选择仍归 reactor/planner。
- self_actualization 只衰减不满足（无事件源），指标解读时该维仅作基线漂移观察。
- 不做日界需求对账回写；reflector 只读摘要。
- 不做认知层（attitudes / government_trust 等，Phase 2）、不做群体需求。
- 不新增迁移、不新增上下文字段、不新增事件分类器；needs 关闭的 scenario 与旧 run 完全不受影响。
- 经济调制只读 `AgentEconomicState`，不写任何经济数据；economy-off 时需求层独立可跑。

## 8. 风险与对策

| 风险 | 对策 |
|------|------|
| 衰减率拍脑袋，匮乏循环与 run 时长不匹配（跑不到匮乏或瞬间贴地） | 离线回放校准先行（情感层同款流程），校准目标写死：一个游戏日内出现可观测匮乏循环 |
| 满足事件过强导致全维顶满（情感层饱和教训重演） | 目标逼近式天然有界 + 单 tick 满足增量上限；回放指标含"顶满率" |
| 经济调制引入 sim ↔ store 读依赖，事务内查询放大 | 每 tick 单次批量查询本 run 全部经济状态；纯函数调制可单测 |
| 5 维同时演化，行为效应归因困难 | 不做分维门控（复杂度不值），改用 run_quality need_action 关联指标逐维观察 + 每档 ≥2 组对照 |
| LLM 对 dominant_need 摘要不敏感，需求不影响行为 | N2 同时做 prompt 提示段与 system.md 规则；N3 用 need_action 关联验证，无效再加强提示权重（情感层同款预案） |
| prompt 上下文膨胀 | 摘要限一行 + dominant_need 小结构，5 维原始值不注入（self_status 已有） |

## 9. 与经济系统 Phase 9 的排期关系

- **N1 / N2 不依赖经济 M2**：经济调制读取的 food_security / housing_security / cash_cents 在 M1 已全部就位，可立即开工。
- **经济 M2 的动机侧依赖 N2**：买房 / 消费动作的决策上下文应带 dominant_need，否则交易行为缺内在动机。
- 推荐顺序：**N1 → N2 → 经济 M2 →（N3 ∥ 经济 M3）**，需求 × 市场的基线对照在 M2 落地后一次执行。

## 10. 评审记录（2026-10-06）

- 评审输入：MENTAL_STATE_MODEL.md §3.3/§6/§7.3、FEATURE_MENTAL_STATE.md 落地范式与调参教训、经济 M1 已落地的经济事实表、roadmap P1"需求层范围评审"事项（同时是 FEATURE_ECONOMY.md §3.2 约定的 M2 启动前置）。
- 范围结论：5 维结构一次定型、v1 事件规则覆盖 4 维（self_actualization 占位）；动力学 = 慢衰减 + 有界满足 + 经济调制；注入走既有 `self_mental_state` 摘要不加字段；门控独立 `capabilities.needs`。
- 接口结论：需求层对经济层**只读不写**；反向影响仅经决策上下文（prompt-mediated），无硬编码映射——与"LLM 出意图、代码守恒"的既有原则一致。
- 排期结论：见 §9；N1 可先行，对照 run 等经济 M2 后合并执行。

## 11. 参考资料

- 模型设计：[engineering/world_design/MENTAL_STATE_MODEL.md](../engineering/world_design/MENTAL_STATE_MODEL.md)（§3.3 需求层、§6 摘要字段预留）
- 落地范式先例：[FEATURE_MENTAL_STATE.md](FEATURE_MENTAL_STATE.md)（事务链 / 门控 / 回放校准 / 对照方法全套）；`backend/app/sim/mental_state.py`（叶子模块纯函数）、`backend/app/scenario/bundle_world/state.py`（apply_mental_state）
- 经济事实来源：[FEATURE_ECONOMY.md](FEATURE_ECONOMY.md) §3.2（接口预留）、`backend/app/store/models.py`（AgentEconomicState）、`backend/app/sim/economic_state_service.py`
- 校准与对照：`backend/scripts/mental_state_replay.py`、[operations/MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md)
- 相关待办：[BACKLOG.md](BACKLOG.md)"结构化心智模型"条目；[engineering/roadmap.md](../engineering/roadmap.md) Phase 10
