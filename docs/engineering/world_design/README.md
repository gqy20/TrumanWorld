# 世界规则与场景设计

[规则系统](../WORLD_RULE_SYSTEM.md) · [治理与生计](GOVERNANCE_ECONOMIC_MVP.md) · [场景示例](NARRATIVE_WORLD_WORLD_DESIGN.md) · [早期设计草案](../../archive/README.md#世界规则草案)

## 从场景到治理

| 阶段 | 输入与处理 | 可检查的结果 |
|---|---|---|
| 1 装配 | `bundle_registry.py` 读取 `rules.yml`、`policies/default.yml`、`constitution.md`，装配 `WorldDesignRuntimePackage` | 文件缺失时分别使用空规则、平台默认政策、空文本 |
| 2 事实 | `fact_resolver.py` 解析 `actor.*`、`target_agent.*`、`target_location.*`、`world.*`、`policy.*` | 事实字段由运行时解析，规则不直接引用 Python 字段 |
| 3 裁决 | `rule_evaluator.py` 按 `action_types` 和事实条件匹配，根据优先级与决策排序 | `rule_evaluation` 包含裁决和 `matched_tags`。`ActionResolver` 仍执行物理校验 |
| 4 执行 | `governance_executor.py` 根据裁决、检查强度和治理信号决定处置 | 事件通过 `governance_execution` 记录 `allow / warn / block / record_only` |
| 4.5 留痕 | `governance_consequences.py` 更新计数和 `governance_attention_score` | 警告与阻断增量按政策配置，注意分按天衰减，影响 `current_risks` |
| 5 关系 | 关系更新读取裁决、治理结果与双方注意分 | 注意分高时信任和亲近增长减弱。`relationship_impact` 可附治理决定与原因 |

`impossible` 固定阻断。`soft_risk` 默认警告并允许继续。`violates_rule` 依据 `inspection_level` 及 `subject`、`sensitive_location` 等信号决定警告或阻断。`allowed` 仍需通过基础执行检查。

### 心智模型

[情绪](../../product/FEATURE_MENTAL_STATE.md)与[需求](../../product/FEATURE_NEEDS.md)已写入 `Agent.status.mental_state`，随事件和时间更新。详见[情绪对照实验](../../operations/MENTAL_STATE_BASELINE_RUN.md)。需求展示、参数校准和认知层的范围见[心智模型](MENTAL_STATE_MODEL.md)与[产品需求池](../../product/BACKLOG.md)。

## 从事件追到人物记忆

- `record_only / warn / block` 写入 `governance_records`，可按个人、运行和决定类型查询。重复违规依据 `observation_count` 和 `warning_count` 判断升级。
- `governance_execution.reason` 与 `rule_evaluation.reason` 可进入长期记忆。检索前缀为 `Governance warning:`、`Governance block:`、`Rule risk:` 和 `Rule block:`。
- 关系变化根据事件、地点、时段和角色计算。上下文派生 `relationship_level`，保留场景设定的 `relation_type`。见[关系模型](RELATIONSHIP_MODEL.md)。

## 仍需验证

- 政策对关系增量、声誉与经济后果的影响，双边不对称与恢复速度。
- 申诉、复核和豁免的权限边界。现有治理由平台执行，未引入独立执法居民。
- 议题态度如何随个人接触的信息变化。保留 `mood`、`Memory.emotional_valence` 和 `governance_attention_score` 各自的含义。
