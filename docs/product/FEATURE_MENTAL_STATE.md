# 结构化心智状态：情感层（Mental State Phase 1.1）

状态：已立项（落地设计稿；模型设计见 [MENTAL_STATE_MODEL.md](../engineering/world_design/MENTAL_STATE_MODEL.md)）。

## 1. 目标

把居民的"内部心理状态"从零散信号收敛为结构化、持续演化、可进入决策上下文的正式模型，第一期只做**情感层**：

1. 统一的 `mental_state.emotions`（简化版：4 种基础情绪 + 唤醒度，派生效价与主导情绪）。
2. 事件驱动的快层更新：每个 tick 内根据事件确定性更新，随 tick 事务原子持久化。
3. 注入 reactor / planner / reflector 决策上下文，让"心情"真正影响行为选择。
4. 前端 agent 详情页可见（心智信号卡），run_quality 可评估情绪轨迹。

非目标（明确排除，见 §7）：需求层、认知层、楚门怀疑信念化（留给 Phase 1.2 / Phase 2）、群体心智。

验收口径（M3 完成时校准）：

- 同一 run 内，社交被拒的居民在后续 tick 的上下文中呈现可观测的负面情绪信号，且行为分布与基线 run 有可解释差异。
- 情绪更新完全确定性（同事件流 → 同状态），与 cognition backend 无关，heuristic 模式可跑。
- 情绪写入失败时与 events / memories / relationships 一起回滚，不留半更新状态。

## 2. 背景：现状与差距

- 反应器上下文里**没有任何情绪信号**：`build_agent_world_context`（`backend/app/sim/runtime_context_utils.py`）注入的 `self_status` 只带 `energy`、告警指标和治理关注度。
- `mood` 只存在于日界反思：reflector 输出 mood → 写进 `Memory(daily_reflection).emotional_valence` + `metadata_json.mood`（`backend/app/sim/day_boundary.py`），但 **`emotional_valence` 从未被读回**，不进上下文。
- 治理关注度有一个必须避开的坑：`governance_consequences.py` 只改内存里的 `WorldState.AgentState.status`，不回写 ORM，**每个 tick 后即丢失**——情感层必须走 ORM 持久化路径。
- 已有完美先例：`subject_alert` 的落地模式——scenario state updater 在 tick 事务内改 `Agent.status`、flush 不 commit、下一 tick 由 `world_loader` 读回、经 `self_status` 自动进上下文、经 `AgentDetailResponse.status` 自动进前端。情感层完全复用这条链。

## 3. 总体思路：双层情绪模型

```text
快层（本特性）：tick 内事件驱动，确定性规则更新，随 tick 事务原子写入
    Agent.status["mental_state"]["emotions"]
    │ 下一 tick 自动回流：world_loader → self_status → 决策上下文
    ▼
慢层（既有，保持不动）：日界反思产出 mood / emotional_valence
    Memory(daily_reflection) —— 作为日界"对账锚点"回写快层（§4.4）
```

- 情绪更新是**确定性代码**（事件 → 增量规则表），不是 LLM 调用：三种 cognition backend（claude_sdk / langgraph / heuristic）行为一致，测试无需外部依赖。
- 派生口径与 reflector 的 mood 词汇表（happy/satisfied/neutral/tired/anxious/lonely）对齐，两层说同一种语言。

## 4. 接入设计

### 4.1 数据结构（简化版 EmotionalState）

```jsonc
// Agent.status 新增子对象（沿用 JSON 列，无迁移；避开已占用键：
// energy / suspicion_score / governance_attention_score / warning_count / observation_count）
{
  "mental_state": {
    "emotions": {
      "joy": 0.12,       // [0,1] 4 种基础情绪，存原始值
      "sadness": 0.05,
      "fear": 0.03,
      "anger": 0.0,
      "arousal": 0.30    // [0,1] 唤醒度，基线 0.3
    },
    "last_change": {
      "tick": 214,       // 最近一次有效更新
      "reason": "talk_rejected"  // 触发事件类型
    }
  }
}
```

- `valence` 与 `dominant_emotion` **派生不存储**（单一事实源，避免漂移）：`valence = joy − (sadness + anger + fear) / 3`；`dominant = argmax(基础情绪)`；mood 标签按 valence/arousal 象限映射到 reflector 词汇表。
- 全部值 clamp [0,1]、保留 4 位小数（与 subject_alert 约定一致）。
- 初始值：seed 默认全低 + arousal 0.3；`agents/<name>/initial.yml` 可选 `mental_state` 块覆盖（`BundleWorldSeedBuilder` 现有 seeding 流程内加一行解析）。

### 4.2 事件驱动更新链（核心，走 subject_alert 同一条事务链）

新增 `BundleWorldStateUpdater.apply_mental_state(run_id, events)`（no-commit 入口）+ `persist_mental_state()`（独立提交入口），与 `apply_subject_alert` 并列（`backend/app/scenario/bundle_world/state.py`）。挂载点两条 tick 路径都要接：

1. **inline 路径**：`TickEventWriter._persist_events_in_transaction`（`backend/app/sim/tick_event_writer.py`，`scenario.update_state_from_events` 调用处，在 memories / relationships 之后）→ `BundleWorldScenario.update_state_from_events` 内新增调用。整个链在 tick 事务内，由 `SimulationService.run_tick` 统一 commit/rollback。
2. **isolated 路径**：`IsolatedTickRunner.run` 的 `write_scenario.update_state_from_events`（`backend/app/sim/isolated_tick_runner.py`）同构接入。

目标档位表（`MENTAL_STATE_TARGETS`，2026-10-01 经离线回放校准，见 [MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md)）。

**目标逼近式更新**（替代最初的线性增量——线性累积的稳态 ≈ 输入率/(1−衰减) ≈ 66× 单 tick 输入，必然饱和，实验 v2 已实证）：

```text
V' = V + α × (target − V)     # α = 0.5；重复同类事件收敛到目标档位本身
```

| 触发类别 | 事件 | 情绪目标 |
|------|------|------|
| social | talk / speech（主动社交） | joy 0.5, arousal 0.55 |
| listen | listen（被动倾听，档位低于主动） | joy 0.25, arousal 0.4 |
| rejected | `*_rejected`（动作被拒/受阻） | sadness 0.8, anger 0.7, arousal 0.7 |
| governance_warn | 治理警告/拦截 | fear 0.85, anger 0.65, arousal 0.8 |
| governance_notice | record_only / 规则风险 | fear 0.45, arousal 0.5 |
| director | `director_*`（导演事件/广播） | fear 0.4, arousal 0.6 |
| work | work | joy 0.35, arousal 0.55 |
| rest | rest | joy 0.35, arousal 0.12 |
| move | move | arousal 0.45 |

- 治理/规则反馈的判定复用事件 payload（`governance_execution` / `rule_evaluation`），`decision=allow/allowed`（无治理后果）不参与归类、按动作类型分类。
- 单事件只归入一个触发类别，同一 tick 多事件按事件顺序逐次逼近（参与人排序保证确定性）。
- 更新时同步写 `last_change`；无匹配事件的 tick 只做衰减（§4.4）。
- **不碰内存态陷阱**：更新直接改 ORM `Agent` 行并 `flush()`，不通过 `WorldState.AgentState.status`（那是易失的）。

能力门控：scenario yml `semantics` 增加 `mental_state_enabled`（默认 true，参照 `subject_alert_tracking` 的 runtime_config 机制），open_world / campus 可关闭。

### 4.3 决策上下文注入

三层注入，成本递增：

1. **零成本自动层**：`self_status` 就是完整 `Agent.status`，`mental_state` 子对象自动进入 reactor 上下文（`runtime_context_utils.py` 现状）。
2. **派生摘要层（主要注入点）**：`build_agent_world_context` 新增 `self_mental_state` 派生字段——`{mood_label, dominant_emotion, valence, arousal, last_change}`，数值加工成 LLM 友好的一行摘要。planner / reflector 的基础世界上下文（`day_boundary.py` 的 `_build_basic_world_context`）同样带上。
3. **提示词层**：`prompt_loader._render_decision_context_hints` 新增"当前心理状态"提示段（与"待回应对话"/"偶遇判断"并列）；`system.md` 认知规则加一条：内部状态与外部情境共同决定行为选择。

### 4.4 衰减与日界对账

- **tick 衰减**：每次 `apply_mental_state` 执行时先衰减再逼近事件目标——基础情绪向 0 衰减（×0.8，半衰期约 3 tick）、arousal 向基线 0.3 回归（×0.85，半衰期约 4 tick）。快衰减对应情感层"即时反应、快速变化"的定位，慢演化属于认知层职责。
- **日界对账（reflector 锚点）**：`day_boundary.py` 反思落库后，将快层 4 情绪向反思 mood 映射值收拢（如 mood=anxious → fear/sadness 提升到至少映射强度）。写在反思**自己的独立事务**里（现状即独立 session + commit，严禁并入 tick 事务）。无反思（heuristic 后端）时跳过，快层自然衰减即可。

### 4.5 前端与 API

- API 零改动起步：`GET /runs/{run_id}/agents/{agent_id}` 的 `status` 字段已原样透传 `Agent.status`，`mental_state` 自动可见。
- 前端 `AgentSignalsPanel`（制度摘要/行为流/记忆栈三列）新增**心智卡**：mood 标签 + 4 情绪条形 + last_change 一行说明。`frontend/lib/types.ts` 的 `AgentDetails.status` 已是 `Record<string, unknown>`，补一个 `MentalState` 类型解析即可。
- `AgentMemoryResponse` 顺带补 `emotional_valence` 字段，让反思 mood 也可见（后端 schema + 前端类型各一行级别改动）。

### 4.6 评估

`backend/app/evaluation/run_quality.py` 增加情绪指标：每居民主导情绪分布、valence 均值与趋势、情绪变化事件密度（`last_change` 触发频率）。用于 M3 验收与后续调参。

## 5. 分阶段交付

| 阶段 | 内容 | 行为变化 |
|------|------|----------|
| M1 状态与更新链 | 数据结构 + `apply/persist_mental_state` + 两条 tick 路径挂载 + 衰减 + seed 支持 + 回滚测试 | `Agent.status` 多一个子对象；决策不变 |
| M2 上下文注入 | `self_mental_state` 派生摘要 + prompt 提示段 + system.md 规则 + 日界对账 | reactor/planner/reflector 上下文可见情绪（LLM 后端行为开始受影响） |
| M3 可见与评估 | 前端心智卡 + memory emotional_valence 透出 + run_quality 情绪指标 + 基线/实验 run 对照 | 面向用户的完整闭环 |

准入约束（沿用 roadmap 执行节奏）：

- 先写失败测试再实现；M1 的回滚测试对齐 `test_tick_event_writer.py` 既有约定（memory 写失败 ⇒ events 回滚且 scenario 更新不执行；scenario 更新失败 ⇒ events/memories/relationships 一起回滚——mental_state 加入同一条原子链）。
- 不新增独立 commit 点：mental_state 写入只 flush，commit 归属 tick 事务（inline）或写事务（isolated）。
- 提交粒度建议：`feat(sim): add mental state emotions update chain`、`feat(sim): inject mental state into decision context`、`feat(frontend): show mental state card in agent signals panel`。

## 6. 验收场景

```gherkin
Feature: 居民结构化情感层

  Scenario: 社交被拒后情绪回落且进入下一 tick 上下文
    Given Alice 的 mental_state 情绪基线
    When Alice 的动作以 _rejected 结束并被持久化
    Then Alice 的 sadness 与 anger 上升，last_change 记录该事件
    And 下一 tick 的 reactor 上下文 self_mental_state 反映负面情绪

  Scenario: 情绪更新随 tick 事务原子回滚
    Given 一个正在执行的 tick
    When mental_state 更新前的 memories 写入失败
    Then events 与 mental_state 一起回滚，Agent.status 无半更新痕迹

  Scenario: 情绪更新与 cognition backend 无关
    Given heuristic 后端（无任何 LLM 调用）
    When 同一事件流执行两个 tick
    Then 两次产生的 mental_state 完全一致（确定性）

  Scenario: 情绪自然衰减
    Given Alice 在 tick 200 产生 fear 0.40
    When 之后 50 个 tick 无匹配事件
    Then fear 按衰减系数收敛，arousal 回归基线 0.3

  Scenario: 反思 mood 与快层对账
    Given 晚间反思输出 mood = anxious
    When 反思事务提交
    Then 快层 fear/sadness 被收拢到映射强度
    And tick 事务与反思事务互不嵌套

  Scenario: 前端可见
    Given 一个运行中的 run
    When 打开 Alice 的 agent 详情页
    Then 心智卡显示 mood 标签、4 情绪条形与最近变化
```

## 7. 兼容边界

- 不做需求层（NeedState）、认知层（CognitionState）与楚门怀疑信念化——`subject_alert` 维持现有数值链路，等情感层跑稳后再升级为信念模型。
- 不引入新的 LLM 调用、新的外部依赖、新的表或迁移（`Agent.status` JSON 列足够）。
- reflector 的 mood 落库链路（Memory + emotional_valence）保持独立事务，只新增对快层的对账回写。
- 键名规避 `Agent.status` 已占用键；scenario 语义开关默认开启，可按场景关闭。
- 前端 `status` 字段向后兼容：无 `mental_state` 的旧 run 显示空心智卡。

## 8. 风险与对策

| 风险 | 对策 |
|------|------|
| 增量规则拍脑袋，情绪动得不真实 | 已实证并修复饱和问题（线性增量 → 目标逼近式）；参数经离线回放校准（α=0.5、快衰减），行为层对照验证见 [MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md) |
| 状态漂移 / 派生值与存量不一致 | 只存原始 4 情绪 + arousal，valence/dominant/mood 全部派生 |
| 踩内存态陷阱（更新丢失） | 只走 ORM + flush 路径，参照 subject_alert；回滚测试锁定 |
| LLM 后端对摘要不敏感，情绪不影响行为 | M2 同时做 prompt 提示段与 system.md 规则；M3 用行为分布对照验证，若无效再加强提示权重 |
| prompt 上下文膨胀 | 派生摘要限制为一行 + 一个小结构，原始数值不重复注入（self_status 中已有） |

## 9. 参考资料

- 模型设计：[engineering/world_design/MENTAL_STATE_MODEL.md](../engineering/world_design/MENTAL_STATE_MODEL.md)（三层结构与 Phase 1.1/1.2 拆分的来源）
- 事务与更新链先例：`backend/app/scenario/bundle_world/state.py`（subject_alert）、`backend/app/sim/tick_event_writer.py`、`backend/tests/sim/test_tick_event_writer.py`（回滚测试约定）
- 上下文注入点：`backend/app/sim/runtime_context_utils.py`、`backend/app/agent/prompt_loader.py`、`backend/app/agent/prompts/system.md`
- 日界情绪现状：`backend/app/sim/day_boundary.py`（reflector mood → emotional_valence 落库）
- 相关待办：[product/BACKLOG.md](BACKLOG.md) "结构化心智模型尚未正式落地"；[engineering/roadmap.md](../engineering/roadmap.md) Phase 8
