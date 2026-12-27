# 居民关系模型

2026-03-21 设计基线。关系按运行和方向存储，A 对 B 的信任与 B 对 A 的信任可以不同。后续自主社交策略与实验见[居民架构](../AGENT_WORLD_ARCHITECTURE.md)。

## 当时的实现

### 数据结构

当前关系以 run 级、有向记录持久化：

- `agent_id`
- `other_agent_id`
- `familiarity`
- `trust`
- `affinity`
- `relation_type`

特点：

- 是有向边，不是无向边
- 同一对角色允许 `A -> B` 与 `B -> A` 不同
- `familiarity` 范围为 `0..1`
- `trust` / `affinity` 范围为 `-1..1`

### 初始关系

当前支持从 agent 目录下的 `relations.yml` 读取初始关系，并在 seed 时写入数据库。

这意味着：

- bundle 或 agent 资产可以定义“开局关系”
- 如果没有 seed 数据，关系可从空白开始

### 运行时更新

当前运行时仍主要围绕社交事件更新关系，但已经不再是“无条件加分”的最初版本。

当前自动关系更新路径为：

- 当发生 `talk` / `speech` 事件时
- 对参与双方分别执行一次增量更新

当前默认基础增量仍是：

- `familiarity +0.1`
- `trust +0.05`
- `affinity +0.05`

但这个基础增量已经会被上下文继续调制：

- `policy.social_boost_locations` 可小幅提升 `affinity`
- `policy.sensitive_locations` 会削弱 `trust / affinity`
- `policy.talk_risk_after_hour` 会在晚时段削弱 `trust / affinity`
- `rule_evaluation.decision == soft_risk` 会进一步削弱关系增益
- `governance_execution.warn / block` 会进一步削弱关系增益
- actor 或 target 的 `governance_attention_score` 升高时，也会继续压低关系增益

当前每次关系更新还会把解释结果写回 event payload 的 `relationship_impact`，包括：

- `familiarity_delta / trust_delta / affinity_delta`
- `modifiers`
- `summary`
- `rule_decision / rule_reason / governance_decision / governance_reason`

## 关系变化的解释

种子中的 `relation_type` 保留初始身份。向居民展示时从熟悉度、信任和亲近度派生 `relationship_level`。每次更新都应能从 `relationship_impact` 追溯到事件、方向、增量和治理修正。

早期版本只处理 `talk / speech`，负面影响最多压低正增益。以下模型还讨论了负向增量、时间衰减和策略参数化。

## 推荐的关系演化模型

### 正向变化

推荐第一阶段支持的正向来源：

- 日常对话
- 持续陪伴
- 协助、安慰、保护
- 在社交增强地点的自然互动
- 多日持续的稳定接触

默认影响建议：

- 普通对话：小幅提升 `familiarity`
- 愉快互动：中小幅提升 `affinity`
- 帮助或可靠兑现：中幅提升 `trust`

### 负向变化

推荐第一阶段支持的负向来源：

- 冲突、争吵、拒绝
- 欺骗、失约、背叛
- 在敏感场景中的异常施压或操控
- 长期冷漠或明显疏远

默认影响建议：

- 冲突先伤 `affinity`
- 失信先伤 `trust`
- 长期疏离可缓慢降低 `affinity`

当前实际代码状态：

- 已实现“风险或治理削弱关系增益”
- 尚未实现“关系值出现明确负向扣减”
- 因此目前更准确地说是 `growth suppression`，而不是完整的负向演化模型

### 时间衰减

关系不应永久只涨不跌。

建议引入轻量衰减：

- `familiarity` 衰减最慢，甚至可仅在极长期无接触时下降
- `affinity` 在长期无互动时缓慢回落
- `trust` 不因短期无互动大幅下降，但可在长期缺乏验证时回归中性

### 上下文调制

关系更新幅度应允许被上下文调制。

优先引入的调制项：

- `world.time_period`
- `target_location.type`
- `policy.social_boost_locations`
- `policy.sensitive_locations`
- `policy.subject_protection_bias`
- actor / target 的 `world_role`

例如：

- 在 `cafe`、`plaza` 中的自然社交可获得更高 `affinity` 增益
- 在深夜或敏感区域的异常接触不一定增进关系，甚至可能带来负反馈

当前已落地的最小调制项：

- `policy.social_boost_locations`
- `policy.sensitive_locations`
- `policy.talk_risk_after_hour`
- `rule_evaluation.decision / risk_level / reason`
- `governance_execution.decision / reason`
- actor / target 的 `governance_attention_score`

## 与规则和政策的边界

relationship 更新不应直接硬编码在持久化层里完成全部语义判断。

推荐链路：

1. 动作与事件先进入规则裁决层
2. 规则层判断其是否 `allowed` / `violates_rule` / `soft_risk`
3. 治理执行层决定是否观察到、是否介入、是否产生日志或处罚
4. 后果层再更新 relationship / memory / alert score

这样可以表达：

- 社交发生了，但属于高风险
- 社交被拦截了，因此不更新或反向更新关系
- 社交虽发生，但因敏感环境导致信任下降

## 与 agent 可见摘要的关系

relationship 原始数值不一定直接暴露给 agent。

更适合暴露的是派生后的社会语义，例如：

- `stranger`
- `acquaintance`
- `friend`
- `close_friend`
- `family`

以及有限的可见信息，例如：

- 只对熟人暴露职业
- 只对密友暴露更深背景
- 对陌生人仅暴露可观察线索

这层应由 runtime context 负责组装，而不是让 agent 直接读取数据库关系行。
