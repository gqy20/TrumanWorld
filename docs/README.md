# Truman World 文档

| 要做的事 | 从这里开始 |
|---|---|
| 运行小镇 | [Windows 演示与快捷键](operations/TOWN_DEMO.md) · [Web 启动](../README.md#本地启动-web-控制台) · [导演干预示例](operations/DEMO_INTERVENTIONS.md) |
| 配置开发环境 | [安装与调试](engineering/DEVELOPMENT.md) · [配置项](engineering/CONFIGURATION.md) · [命令行](engineering/CLI.md) |
| 追踪居民行为 | [系统架构](engineering/CURRENT_ARCHITECTURE.md) · [智能体决策与实验](engineering/AGENT_WORLD_ARCHITECTURE.md) · [场景](references/SCENARIOS.md) |
| 接入 UE | [接口与样例](../contracts/README.md) · [对接清单](engineering/INTEGRATION_BACKLOG.md) · [联调结果](engineering/INTEGRATION_TESTING.md) |
| 制作资产 | [资产管线](engineering/ASSET_PIPELINE.md) · [Blender 脚本](engineering/BPY_AUTHORING_GUIDE.md) · [角色](references/characters/README.md) · [街景](references/streetscape/README.md) |
| 部署与排障 | [Railway](operations/RAILWAY_DEPLOYMENT.md) · [日志与指标](operations/OBSERVABILITY.md) · [运行质量](operations/RUN_QUALITY.md) · [降级路径](fallbacks.md) |
| 查询进度 | [下一步](engineering/roadmap.md) · [已交付](../CHANGELOG.md) · [产品需求](product/BACKLOG.md) |

## 功能设计

- 社会演化　[小镇 T1–T3](product/FEATURE_TOWN_SOCIETY.md) · [理论与观察标准](product/FEATURE_SOCIAL_EVOLUTION.md) · [公共林地实验与实施顺序](engineering/SOCIAL_EVOLUTION_PILOT.md)
- 操作与身份　[可玩小镇与首次体验](product/FEATURE_PLAYABLE_TOWN.md)
- 居民与社会　[移动](product/FEATURE_AGENT_TRANSIT.md) · [情绪](product/FEATURE_MENTAL_STATE.md) · [需求](product/FEATURE_NEEDS.md) · [经济](product/FEATURE_ECONOMY.md) · [分层认知](product/FEATURE_JEV_COGNITION.md)
- 场景与画面　[地图](product/FEATURE_WORLD_MAP_V1.md) · [2D 场景](product/FEATURE_WORLD_2D_SCENE.md) · [2.5D 街区](product/FEATURE_VOXEL_2_5D_WORLD_STAGE.md) · [3D 小镇](product/FEATURE_3D_STAGE_V2.md)

## 目录与维护

[产品](product/README.md)收录 `FEATURE_<TOPIC>.md`，新功能在上方补链接。[工程](engineering/README.md)记录实现与接口，[运维](operations/README.md)记录可执行流程，[参考](references/README.md)保存历史方案、估算与演示材料。提交前见[贡献指南](../CONTRIBUTING.md)。

- [AI 玩家试玩](product/FEATURE_AI_PLAYTEST.md)
