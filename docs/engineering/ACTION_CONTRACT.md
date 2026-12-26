# 动作与资源

后端提交活动与资源事实，UE 选择表现。公开[别名表](../../contracts/actions/actions.yml)对应 [live_actions](../../tools/unreal/live.py) 的 ACTIVITY_CLIPS。它只列别名，不能据此判断后端能否执行某项操作。

- 移动优先，使用 movement.id 关联行程。速度以米每秒计，达到 2 且模型有 jog 时使用慢跑。会话另按公开会话处理。
- performing 按 visual_state、current_action、activity_type 的顺序选表现。drink_coffee 对应 drink，坐着时可叠加上身动作。cook 只复用 use_object。缺少片段时保留基础姿态。
- waiting_for_resource 表示候位。排队不产生占用。优先用 object_states 中 occupant_agent_ids 对应的 slot 资源，执行中无该记录时才参考 claimed_resource_ids。
- interaction_id 标识活动、移动或相应事件，resource_id 标识工位。活动和占用都撤销时清除两个绑定并归还道具。UE 本地动作不会修改后端库存或所有权。

新增交接等动作前约定参与者、物品标识、提交时刻、中断与重放行为。别名变化同时更新表和消费测试。
