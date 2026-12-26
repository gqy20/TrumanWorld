# 世界快照与地图

后端通过只读 `GET /api/runs/{run_id}/world` 发布已提交状态。字段类型、必填性和可空性见[响应](../../contracts/world/snapshot.schema.json)。[地图结构](../../contracts/world/map.schema.json)仅描述响应中的 navigation 子树，静态地图资产另行维护。

| 标识 | 消费约定 |
|---|---|
| run.id、tick | 按运行隔离。拒绝串台，忽略倒退帧。同 tick 可以在恢复时重发，不能仅凭 tick 去重 |
| scenario_id、map_id、map_content_hash | 与本地场景核对，地图不匹配时拒绝投影，更新地图需同步样例和绑定 |
| agents[].id、config_id | 前者关联运行中的居民、活动和资源，后者只选资产 |
| movement、activity、object_states | 后端决定移动目标、活动状态与占用。UE 负责路径表现、姿态和插值，见[动作契约](ACTION_CONTRACT.md) |

桥接按白名单生成 live.json。私人记忆、推理、模型请求及未审核字段不得透传。世界 HTTP 接口尚无独立版本协商，navigation.version 描述导航，live_version=1 描述本地帧。新增字段需记录单位、缺失和 null 的区别、默认行为，遵循[兼容流程](COLLABORATION.md)。
