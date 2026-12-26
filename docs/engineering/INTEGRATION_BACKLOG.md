# 后端与 UE 对接清单

基线表示已有自动检查。待设计项不构成已发布接口。变更时由负责人补充示例、兼容策略、双方提交号和验证结果。

| 编号 | 事项 | 负责人 | 状态与验收条件 |
|---|---|---|---|
| INT-001 | 快照与导航 | 后端 | 基线，响应、导出与样例一致 |
| INT-002 | 占用与中断 | UE | 基线，喝咖啡后释放工位和动作绑定 |
| INT-003 | 请求与恢复 | 双方 | 基线，503 后重发和消费确认可追踪 |
| INT-004 | 决策关联 | 后端 | 内部决策报告已落库。公开关联待设计，UE 不读取私人报告，无关联时保持未知 |
| INT-005 | 情绪表现 | 后端 → UE | 待设计，只给公开表现提示，缺失时沿用基础姿态 |
| INT-006 | 短事件补读 | 双方 | 待设计，跨轮询间隔不漏播，重连不重复 |
| INT-007 | 程序化地图语义 | UE | 待设计，逻辑地点稳定，地图变更可检测 |
| INT-008 | 物品交接 | 后端 → UE | 待设计，交接只提交一次，中断不复制物品 |
| INT-009 | 动态建筑 | 双方 | 待设计，增删建筑保留稳定地点引用，旧客户端可降级 |
| INT-010 | 跨天约定 | 后端 | 阶段 D 已覆盖离线约定与隔离。阶段 E 验证真实跨日传播，UE 只消费公开结果 |
| INT-011 | 导演干预回执 | 后端 → UE | 工作台按运行和 request_id 去重，以地点 closed_by_director、power_outage 核对世界变化。GET /api/runs/{run_id}/director/interventions 返回历史，POST /api/runs/{run_id}/director/interventions/{id}/cancel 需要写权限，只解除当前运行中仍生效的干预。检查跨运行拒绝和失败回滚。旧版缺少历史时不展示撤销入口 |
| INT-012 | 居民公开详情与关系 | 后端 → UE | P3.3 通过 agents 的 id、name、occupation、current_location_id 投影详情。位置缺失显示未知，不把角色外观当身份，不下发信任分数和私人记忆 |
| INT-013 | 事件关联与时间线 | 后端 → UE | 以 recent_events 的 id 去重、tick_no 排序，speech 使用 actor_agent_id、target_agent_id 和 payload.message。无公开关联时不推断来源、跨日因果或旁观者知情 |
| INT-014 | 世界时间与运行控制 | 双方 | pause、resume、tick 和 simulation-speed 通过已有接口提交。暂停后手动推进一次，核对 tick 只增加 1 且状态保持暂停。倍速取自 simulation_speed，断线不发指令 |
