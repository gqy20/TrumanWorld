# Truman World 文档中心

> 当前仓库采用轻量文档结构：产品、工程、运维、参考。

## 1. 文档目录

并行开发从[后端与 UE 联调入口](../contracts/README.md)查看分工、契约、样例和验收命令。

| 目录 | 职责 | 说明 |
|------|------|------|
| [product/](product/README.md) | 产品与功能定义 | 说明要做什么、目标用户是谁、功能边界在哪里 |
| [engineering/](engineering/README.md) | 工程与实现 | 当前实现、环境搭建、代码结构、工程约定 |
| [operations/](operations/README.md) | 运维与部署 | 部署、发布、运行质量与 runbook |
| [references/](references/README.md) | 参考材料 | 场景资料、估算、任务拆解、历史设计稿 |

## 2. 快速导航

[工程路线图](engineering/roadmap.md)统一安排下一步工作。[变更记录](../CHANGELOG.md)记录已交付功能。[对接清单](engineering/INTEGRATION_BACKLOG.md)约定前后端可见字段与验收条件。

### 我想演示小镇

1. 按 [Windows 小镇演示](operations/TOWN_DEMO.md) 启动离线脚本、导演镜头或 Live。
2. 用 [导演干预演示](operations/DEMO_INTERVENTIONS.md) 验证邀请、关店和停电在模拟中的效果。

### 我想了解当前系统

1. 看 [engineering/CURRENT_ARCHITECTURE.md](engineering/CURRENT_ARCHITECTURE.md)
   - 多智能体世界的模块职责、状态隔离、决策追踪与开发计划见[智能体架构与实验记录](engineering/AGENT_WORLD_ARCHITECTURE.md)
2. 兼容层、降级路径与风险看 [fallbacks.md](fallbacks.md)
3. 再看 [engineering/DEVELOPMENT.md](engineering/DEVELOPMENT.md)
4. 命令行调试看 [engineering/CLI.md](engineering/CLI.md)
5. 如需题材资料，补看 [references/SCENARIOS.md](references/SCENARIOS.md)

### 我想了解产品方向

1. 看 [product/BACKLOG.md](product/BACKLOG.md)
2. 看 [product/FEATURE_AGENT_TRANSIT.md](product/FEATURE_AGENT_TRANSIT.md)
3. 看 [product/FEATURE_WORLD_2D_SCENE.md](product/FEATURE_WORLD_2D_SCENE.md)
4. 看 [product/FEATURE_VOXEL_2_5D_WORLD_STAGE.md](product/FEATURE_VOXEL_2_5D_WORLD_STAGE.md)
5. 看 [product/FEATURE_3D_STAGE_V2.md](product/FEATURE_3D_STAGE_V2.md)
6. 看 [product/FEATURE_JEV_COGNITION.md](product/FEATURE_JEV_COGNITION.md) - Jev 决策后端与分层认知设计
7. 看 [product/FEATURE_MENTAL_STATE.md](product/FEATURE_MENTAL_STATE.md) - 心智模型情感层落地设计
8. 看 [product/FEATURE_NEEDS.md](product/FEATURE_NEEDS.md) - 心智模型需求层评审立项设计
9. 看 [product/FEATURE_ECONOMY.md](product/FEATURE_ECONOMY.md) - 对象经济系统落地设计
10. 如需历史基线，补看 [references/PRD.md](references/PRD.md)

### 我想准备比赛或面试介绍

1. 看 [references/COMPETITION_INTERVIEW_PITCH.md](references/COMPETITION_INTERVIEW_PITCH.md)
2. 根据场景选用 30 秒版本、2 分钟版本或问答备选

### 我想做技术决策

1. 看 [engineering/CURRENT_ARCHITECTURE.md](engineering/CURRENT_ARCHITECTURE.md)
2. 看 [engineering/WORLD_RULE_SYSTEM.md](engineering/WORLD_RULE_SYSTEM.md)
3. 看 [engineering/world_design/README.md](engineering/world_design/README.md)
4. 看 [engineering/world_design/IMPLEMENTATION_ROADMAP.md](engineering/world_design/IMPLEMENTATION_ROADMAP.md)
5. 如需判断心智模型边界，看 [engineering/world_design/MENTAL_STATE_MODEL.md](engineering/world_design/MENTAL_STATE_MODEL.md)
6. 导演智能体控制链路看 [engineering/DIRECTOR_CONTROL_PLANE.md](engineering/DIRECTOR_CONTROL_PLANE.md)
7. 看 [references/BUILD_VS_BUY.md](references/BUILD_VS_BUY.md)
8. 如需回看 MVP 方案，看 [references/MVP_ARCHITECTURE.md](references/MVP_ARCHITECTURE.md)
9. 如需评估游戏引擎可行性，看 [engineering/GODOT_3D_CLIENT_SPIKE.md](engineering/GODOT_3D_CLIENT_SPIKE.md)
10. 如需实施 Godot 具身世界，看 [engineering/GODOT_WORLD_IMPLEMENTATION.md](engineering/GODOT_WORLD_IMPLEMENTATION.md)
11. 如需制作三维和像素资产，看 [资产管线](engineering/ASSET_PIPELINE.md)、[精制居民复验](references/characters/README.md) 和 [建筑与街景重建](references/streetscape/README.md)
12. 如需编写或审查 Blender Python 构建器，看
    [engineering/BPY_AUTHORING_GUIDE.md](engineering/BPY_AUTHORING_GUIDE.md)

### 我想部署和排障

1. 看 [operations/OBSERVABILITY.md](operations/OBSERVABILITY.md)
2. 看 [operations/RAILWAY_DEPLOYMENT.md](operations/RAILWAY_DEPLOYMENT.md)
3. 看 [operations/RUN_QUALITY.md](operations/RUN_QUALITY.md)
4. 如需本地 Jev 决策端点，看 [operations/JEV_LOCAL_DEPLOYMENT.md](operations/JEV_LOCAL_DEPLOYMENT.md)
5. 如需性能背景，补看 [operations/REACTOR_POOL_BENCHMARK.md](operations/REACTOR_POOL_BENCHMARK.md)

## 3. 文档约定

### 3.1 文档类型

- 功能文档使用 `FEATURE_<TOPIC>.md`
- 工程实现文档使用稳定主题名，如 `CURRENT_ARCHITECTURE.md`、`DEVELOPMENT.md`
- 运维文档优先使用 `RUNBOOK_<TOPIC>.md` 或 `<PLATFORM>_DEPLOYMENT.md`

### 3.2 使用原则

- 新功能文档优先放在 `product/`
- 与代码实现直接相关的说明优先放在 `engineering/`
- 世界制度、规则资产、治理执行、world bundle 设计细节优先放在 `engineering/world_design/`
- 部署、运行和排障优先放在 `operations/`
- 估算、历史稿和分析材料放在 `references/`

## 4. 外部入口

- 项目总览：[../README.md](../README.md)
- 贡献流程：[../CONTRIBUTING.md](../CONTRIBUTING.md)
- 版本记录：[../CHANGELOG.md](../CHANGELOG.md)
