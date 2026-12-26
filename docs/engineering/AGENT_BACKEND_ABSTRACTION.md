# 居民认知后端

[AgentCognitionBackend](../../backend/app/cognition/interfaces.py) 定义三个调用。仿真层通过 [AgentRuntime](../../backend/app/agent/runtime.py) 组织输入，后端通过[认知类型](../../backend/app/cognition/types.py) 接收请求。

| 时机 | 入口 | 请求 | 返回 |
|---|---|---|---|
| 清晨 | run_planner → plan_day | PlanningInvocation | 当日计划或空值 |
| 需要决策时 | react → decide_intent → decide_action | AgentActionInvocation | AgentDecisionResult |
| 日终 | run_reflector → reflect_day | ReflectionInvocation | 反思与成长提议或空值 |

RuntimeContext.for_backend 只传递 Run、Tick、个人记忆、工具授权开关和计量回调。数据库引擎和内部诊断记录留在仿真侧。三个后端直接接收同一份动作请求。规划和反思共用人物动机装配，分别应用任务预算和提示词。

- LangGraph 可使用文本或结构化请求，工具调用由 [DecisionTools](../../backend/app/agent/capabilities.py) 执行。
- Claude SDK 使用同一授权目录生成 MCP 工具。需要个人工具时绑定当前记忆快照，规划和反思独立调用。
- heuristic 执行确定性决策，规划与反思返回空值。

动作必须经过世界裁决。反思提议必须通过来源和状态校验。新增后端时在[注册表](../../backend/app/cognition/registry.py) 接入，复用[离线决策测试](../../backend/tests/evaluation/test_agent_world_baseline.py)核对最终请求和实际动作。配置见[配置说明](CONFIGURATION.md)，持久化边界见[当前架构](CURRENT_ARCHITECTURE.md)。
