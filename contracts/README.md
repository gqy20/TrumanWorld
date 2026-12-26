# 后端与 UE 联调入口

两个工作树从各自的仓库根运行 `make contracts-check`。它调用 FastAPI 测试客户端和真实 Live 投影，HTTP 故障与 UE 消费由测试模拟，无需编辑器、外部模型或会员账户。

| 对接项 | 约定 | 可执行依据 |
|---|---|---|
| 分工与合并 | [协作流程](../docs/engineering/COLLABORATION.md) | [仓库规则](../AGENTS.md) |
| 世界与地图 | [世界契约](../docs/engineering/WORLD_CONTRACT.md) | [快照](world/snapshot.schema.json) · [导航](world/map.schema.json) |
| 动作与资源 | [动作契约](../docs/engineering/ACTION_CONTRACT.md) | [动作别名](actions/actions.yml) |
| 排障 | [跨端日志](../docs/engineering/OBSERVABILITY.md) | [日志结构](observability/event.schema.json) |
| 回归 | [联调验收](../docs/engineering/INTEGRATION_TESTING.md) | [场景](fixtures/) · [消费测试](../tools/unreal/test_contracts.py) |
| 待协商变更 | [对接清单](../docs/engineering/INTEGRATION_BACKLOG.md) | 每项标注责任方、状态与验收条件 |

世界结构由后端模型导出，修改模型后运行 `make contracts-export` 并审查差异。动作表由 UE 维护，测试与运行时代码逐项比对。日志结构由双方共同维护。以上文件只用于开发和回归，运行时无需读取本目录。
