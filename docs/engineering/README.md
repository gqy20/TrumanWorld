# Engineering Docs

工程与实现目录。

适合放置：

- 当前实现说明
- 环境搭建
- 测试与质量规范
- 代码结构说明

当前文档：

- [CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md)
- [AGENT_WORLD_ARCHITECTURE.md](AGENT_WORLD_ARCHITECTURE.md) - 多智能体世界架构提案、模块边界与分阶段验收
- [DEVELOPMENT.md](DEVELOPMENT.md)
- [后端与 UE 联调入口](../../contracts/README.md) - 分工、世界状态、动作、日志、验收与待办
- [UNREAL_AUTOMATION.md](UNREAL_AUTOMATION.md) - UE5.9 工程、沙盒生成、自动化测试和截图
  - [UE 与后端协作契约](UNREAL_AUTOMATION.md#ue-与后端协作契约) - 世界快照、字段归属、请求追踪和联调验收
- [UNREAL_AI_NATIVE_WORKFLOW.md](UNREAL_AI_NATIVE_WORKFLOW.md) - UE 客户端的架构边界、AI-Native 开发规范与资产路线
- [CLI.md](CLI.md) - 统一命令行控制、自动化与调试入口
- [GODOT_3D_CLIENT_SPIKE.md](GODOT_3D_CLIENT_SPIKE.md) - Godot Web 3D 客户端前置技术验证计划
- [GODOT_WORLD_IMPLEMENTATION.md](GODOT_WORLD_IMPLEMENTATION.md) - Godot 具身世界客户端、地图管线与后端模拟的完整实施方案
- [ASSET_PIPELINE.md](ASSET_PIPELINE.md) - Blender 5.2、bpy、MMX 提示词与像素贴图资产管线
- [BPY_AUTHORING_GUIDE.md](BPY_AUTHORING_GUIDE.md) - BPY 场景构建、上下文边界、GLB 导出与审查规范
- [EVENTS_INCREMENTAL_QUERY.md](EVENTS_INCREMENTAL_QUERY.md) - 事件增量查询（✅ 已实现）
- [PERSISTENCE_REFACTOR_PLAN.md](PERSISTENCE_REFACTOR_PLAN.md) - persistence / tick 写入事务边界重构计划
- [roadmap.md](roadmap.md) - 近期工程重构路线图
- [AGENT_BACKEND_ABSTRACTION.md](AGENT_BACKEND_ABSTRACTION.md) - Agent backend 解耦与 Claude/LangGraph 双选设计
- [SCENARIO_DECOUPLING_MIGRATION.md](SCENARIO_DECOUPLING_MIGRATION.md) - 场景解耦迁移结果与当前规范字段
- [WORLD_RULE_SYSTEM.md](WORLD_RULE_SYSTEM.md) - 平台级世界宪法 / 规则系统 / 社会演化机制设计
- [world_design/README.md](world_design/README.md) - world 设计专题目录，细化资产层、治理执行层与落地路线

world design 当前状态：

- 已落地最小闭环：bundle 资产加载、runtime package、facts、最小 rule evaluator、最小 governance executor / consequences、timeline 解释链、agent 轻量摘要
- 已落地最小经济与治理运营接口：governance ledger、cases / restrictions API、agent economic summary API
- 心智模型已有情绪与需求更新链。个人信念、前端完整治理与经济运营视图、社会演化仍待扩展
