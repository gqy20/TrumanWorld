# 规则裁决与治理执行

2026-03-21 设计基线。规则判断动作是否违规，治理策略决定是否介入，处置结果再影响记忆和关系。案件和限制见[实施记录](GOVERNANCE_ECONOMIC_MVP.md)。

## 裁决结果

- 当前已实现 `allow / record_only / warn / block`
- `soft_risk` 当前会继续执行，并进入 `warn`
- `impossible` 当前直接映射为 `block`
- `violates_rule` 当前会根据 policy 与治理信号决定 `warn` 或 `block`
- `warn / block` 当前已可写入最小长期状态
- `record_only / warn / block` 当前已进入独立治理 ledger
- agent 与 director 当前都已可查询治理历史
- 治理状态已经开始影响 relationship 后果
- `governance_execution.reason` 与纯 `rule_evaluation.reason` 当前都已进入最小长期记忆闭环

## 三层职责

### 规则层

负责定性：

- 行为是否合法
- 是否违规
- 是否属于高风险行为
- 命中了哪条规则

规则层输出不应只有简单 `accepted/rejected`。

第一版建议至少区分：

- `allowed`
- `violates_rule`
- `impossible`

说明：

- `allowed`：制度允许
- `violates_rule`：制度不允许，但不等于物理上不能发生
- `impossible`：系统或物理条件下无法执行

### 治理执行层

负责把制度边界变成现实世界中的执行。

例如：

- 有没有被观察到
- 当前巡查强度高不高
- 是否要立即拦截
- 是否只做警告或记录
- 是否触发更高层次干预

这层更接近“政府/治理机制”，但第一阶段不必做成独立政府 agent。

更适合先做成一个平台级执行器。

### 后果层

负责把执行结果写入长期状态。

例如：

- 违规记录
- 声誉变化
- alert score 上升
- location 或 policy 状态变化
- timeline 审计信息

当前最小实现已经覆盖：

- `warning_count`
- `observation_count`
- `governance_attention_score`
- `current_risks`
- agent memories 中的治理反馈与规则反馈
- relationship 侧的最小后果扩散
- `governance_records` 审计记录

## 资产化建议

### `rules.yml`

主要负责：

- 行为触发条件
- 制度判断
- 风险标记
- 规则解释 key

### `policies/*.yml`

主要负责：

- 巡查强度
- 敏感区域
- 特定时段风险参数
- 例外政策
- 对主体的保护偏置

也就是说：

- `rules` 负责定性
- `policies` 负责执行环境

当前还未完全做到的部分：

- relationship 后果参数仍未完整迁入 `policies`
- 记忆写入规则仍未抽成独立可配置 policy
- 动态 overlay 目前主要覆盖 world effects，到更细粒度执行调参还不完整
- director 视图当前仍是查询与筛选层，不是完整治理分析面板

### 选择性执法的实现分层

建议把“是否需要执法 agent”拆成两个阶段处理。

第一阶段：

- 不引入执法智能体
- 先做平台级 `enforcement provider`
- 由 deterministic / probabilistic 模型决定：
  - 是否被观察到
  - 是否被记录
  - 是否升级为 `warn`
  - 是否升级为 `block`

第二阶段：

- 保留同一套 enforcement provider 接口
- 再允许其中一部分决策由执法 agent 接管
- 执法 agent 负责“谁在场、谁看见、谁介入”
- 规则裁决、审计格式、后果持久化仍由平台掌握

默认建议：

- 当前仓库先实现第一阶段
- 不要在治理语义尚未稳定时先引入执法 agent

当前判断：

- 这个判断仍然成立
- 当前代码已经足以支持继续做平台级治理，不需要为了“像社会治理”而过早引入执法 agent
- 更合理的顺序仍然是先把治理历史、后果扩散和治理分析能力做扎实

## 第一阶段选择性执法的最小输入

平台级选择性执法模型，建议最少读取以下输入：

- `rule_evaluation.decision`
- `rule_evaluation.risk_level`
- `rule_evaluation.matched_tags`
- `policy.inspection_level`
- `policy.sensitive_locations`
- `policy.subject_protection_bias`
- `world.time_period`
- `actor.status.governance_attention_score`
- 当前地点与主体距离或主体相关信号

它们不一定都直接决定拦截，但至少应共同影响：

- `observation_score`
- `intervention_score`
- `record_only / warn / block` 的升级路径

## 第一阶段建议的执行语义

建议把当前“命中规则后直接映射治理结果”的模型，逐步过渡为：

1. 规则层先输出 `allowed / soft_risk / violates_rule / impossible`
2. 执行层先计算 `observed: true/false`
3. 若未观察到，可输出 `allow` 或 `record_only`
4. 若已观察到，再根据风险、地点、主体保护等级决定 `warn / block`
5. 后果层再决定写入多少长期状态

这样可以表达：

- 同样的违规，不一定每次都被发现
- 同样被发现，不一定每次都被拦截
- 高风险、主体附近、敏感地点更容易从 `warn` 升级为 `block`

执法者的位置、巡逻、观察与权限未纳入本阶段。

## 建议的 provider 接口草案

为了后续可平滑替换成执法 agent，第一阶段就应把执行器收敛成稳定接口。

建议最小输出结构至少包含：

```yaml
governance_execution:
  decision: allow | record_only | warn | block
  reason: string
  observed: true | false
  observation_score: 0.0
  intervention_score: 0.0
  matched_signals: []
```

说明：

- `decision` 继续作为现有兼容主字段
- `observed` 用于表达是否真的被世界治理机制发现
- `observation_score` 用于解释“为什么这次被看到/没被看到”
- `intervention_score` 用于解释“为什么只是警告/为什么升级到拦截”
- `matched_signals` 保持解释链兼容

这样未来即便改成执法 agent，也仍可以要求它输出同一份结构，再交给平台持久化。

当前已落地的附加持久化：

```yaml
governance_record:
  id: string
  run_id: string
  agent_id: string
  tick_no: int
  source_event_id: string | null
  location_id: string | null
  action_type: string
  decision: record_only | warn | block
  reason: string | null
  observed: true | false
  observation_score: 0.0
  intervention_score: 0.0
  metadata: {}
```

这意味着当前治理链路已经有两层留痕：

- event payload 中的即时解释
- governance ledger 中的独立审计记录

但仍然没有：

- 执法主体
- 审批流
- 司法/复核流
- 经济处罚账户
