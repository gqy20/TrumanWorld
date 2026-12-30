# 后端与 UE 对接清单

基线表示已有自动检查。待设计项不构成已发布接口。变更时由负责人补充示例、兼容策略、双方提交号和验证结果。

| 编号 | 事项 | 负责人 | 状态与验收条件 |
|---|---|---|---|
| INT-001 | 快照与导航 | 后端 | 基线，响应、导出与样例一致 |
| INT-002 | 占用与中断 | UE | 基线，喝咖啡后释放工位和动作绑定 |
| INT-003 | 请求与恢复 | 双方 | 基线，503 后重发和消费确认可追踪 |
| INT-004 | 决策关联 | 后端 | 内部决策报告已落库。公开关联待设计，UE 不读取私人报告，无关联时保持未知 |
| INT-005 | 情绪表现 | 后端 → UE | 待设计，只给公开表现提示，缺失时沿用基础姿态 |
| INT-006 | 短事件补读 | 后端提供，UE 消费 | GET /api/runs/{run_id}/events/public?since_tick=3&through_tick=7，返回 {"events":[...],"truncated":false}。包含两端 tick，按公开快照事件格式返回，UE 按 id 去重。截断须记录，404 退回快照。验证跨轮询、重连、隐私和分页边界 |
| INT-007 | 程序化地图语义 | UE | 待设计，逻辑地点稳定，地图变更可检测 |
| INT-008 | 物品交接 | 后端 → UE | 待设计，交接只提交一次，中断不复制物品 |
| INT-009 | 动态建筑 | 双方 | 待设计，增删建筑保留稳定地点引用，旧客户端可降级 |
| INT-010 | 跨天约定 | 双方 | [三组赴约回放](INTEGRATION_TESTING.md#三组跨日赴约)已核对正常、停电改约和恢复供电。待连续跟拍出门至会面，区分改约提议、同意和实际到场。允许未履约，缺少公开证据时保持未知 |
| INT-011 | 导演干预回执 | 后端 → UE | 工作台按运行和 request_id 去重，以地点 closed_by_director、power_outage 核对世界变化。GET /api/runs/{run_id}/director/interventions 返回历史，POST /api/runs/{run_id}/director/interventions/{id}/cancel 需要写权限，只解除当前运行中仍生效的干预。检查跨运行拒绝和失败回滚。旧版缺少历史时不展示撤销入口 |
| INT-012 | 居民公开详情与关系 | 后端 → UE | P3.3 通过 agents 的 id、name、occupation、current_location_id 投影详情。位置缺失显示未知，不把角色外观当身份，不下发信任分数和私人记忆 |
| INT-013 | 事件关联与时间线 | 后端 → UE | 以 recent_events 的 id 去重、tick_no 排序，speech 使用 actor_agent_id、target_agent_id 和 payload.message。跨日赴约按可选 payload.outing_id 关联原邀约。无公开关联时不推断来源、跨日因果或旁观者知情 |
| INT-014 | 世界时间与运行控制 | 双方 | pause、resume、tick 和 simulation-speed 通过已有接口提交。暂停后手动推进一次，核对 tick 只增加 1 且状态保持暂停。倍速取自 simulation_speed，断线不发指令 |
| INT-015 | 行为与动作阶段 | UE | [居民检查](../../tools/unreal/resident_check.py)对齐意图、地点和交互，检查动作切换与阻塞。HUD 区分计划、接近、候位与实际执行，不将意图计为履约 |

F1–F7 的检查点、社交评分和参数审核是后端离线能力。接口回归与打包版证据见[联调验收](INTEGRATION_TESTING.md)。

## INT-016 小镇社会

后端在世界快照顶层提供可选 `town_society`。主线按白名单投影给 UE。下列为字段示例，数组可空。金额用整数分，时间为模拟 tick，人员引用与 agents.id 一致。只传可向导演公开的摘要，不传私聊、隐性关系和私人决策。缺字段或旧版隐藏对应内容。

```json
{
  "residents":[{"id":"a","cash":1000,"income":300,"spent":150,"arrears":0}],
  "businesses":[{"id":"b","name":"街角咖啡馆","location_id":"cafe","balance":8500,"price":150,"stock":12,"sales":1200,"costs":400,"wages":300,"arrears":0,"closing_hour":21}],
  "issues":[{"id":"i","title":"延长营业","proposer_id":"a","status":"open","support":2,"oppose":1,"abstain":0,"deadline":48,"result":"","positions":[{"id":"a","stance":"support","reason":"增加收入"}]}],
  "contracts":[{"id":"c","kind":"loan","from_id":"a","to_id":"b2","amount":500,"due":48,"status":"active","compensation":0}],
  "organizations":[{"id":"o","name":"互助组","goal":"周转","balance":1000,"members":[{"id":"a","role":"负责人"}]}]
}
```

`town_society.residents[].tier` 为 `core` 或 `ordinary`，旧数据按核心居民处理。普通居民的 `config_id` 是独立编号，`visual_asset_id` 可共享。使用居民 ID 关联投票、账户、记忆和画面，禁止用外观资源标识人物。

雇佣契约的 `from_id` 指向企业，`amount` 是每模拟分钟的工资（分）。借款与合作的金额是总额。通过 `location_id` 关联地点类型，办公室显示服务收入，咖啡馆显示库存和单价。

INT-016 的可选 `projects` 记录 `terrace`、`yard`、`square`。每条记录含位置与占地（UE 厘米）、预算与实付（分，人工已含在实付内）、立场、施工人、使用者及更新时间。ID 对应 UE 预先标定的资源和接触点，客户端不加载提案传入的模型路径。具体字段见[快照协议](../../contracts/world/snapshot.schema.json)。项目事件按 `project_id` 追踪。

`site` 的 0 和 1 对应候选地 A 和 B。`complaints`、`moves` 分别累计投诉和移位。`decision`、`source` 记录建议和来源。企业 `visitors`、`served`、`lost` 统计来客、成交和流失，`wait_minutes` 累计等待分钟。`sales` 已含 `outdoor_sales` 和 `meal_sales`。旧快照缺字段时保持可读。

公开事件为 `town_business`、`town_issue`、`town_contract`、`town_organization` 和 `town_project`。同一运行重发不重复记账或执行决议。按公开事件 ID 去重，使用 payload.issue_id、contract_id、organization_id 或 business_id 追踪。UE 不从气泡推断交易。经营成本与工资分列，成本不含工资。

## INT-017 多身份控制（P0）

后端提供，UE 由主线接入。受信任的宿主创建身份，游戏端只接收对应的随机 Bearer 令牌。启用 `TRUMANWORLD_PLAY_SESSIONS_ENABLED=true` 并配置 `TRUMANWORLD_DEMO_ADMIN_PASSWORD`。默认关闭，旧版行为不变。启用后旧 /api/runs 全部端点（包括完整快照、导演数据、列表）仅接受受信任宿主的 X-Demo-Admin-Password，不能把宿主密钥交给角色客户端。新接口挂在 /api/runs/{run_id}/play 下，除创建外都传 Authorization: Bearer <token>，禁止在 URL 或日志中传令牌。

- POST /sessions（宿主口令）请求 `{"role":"truman"}`、`{"role":"resident","agent_id":"<居民ID>"}`、`{"role":"observer"}` 或 `{"role":"director"}`，返回 `{"token":"<仅此一次>","role":"truman","agent_id":"<主角ID>","ttl_seconds":60}`。主角由场景确定，居民不得指定主角。每个角色同一时间仅一个接管者，导演和观察者不占人物。
- GET /view 返回 `{"tick":3,"role":"truman","agent_id":"a","agents":[{"id":"a","name":"楚门","location_id":"home"}],"locations":[{"id":"home","name":"住宅"}],"pending":false}`。角色只见自己与同地居民，以及地图地点目录。观察者和导演见全镇位置。无记忆、目标、角色秘密、导演指令、事件原文或全量世界。观察者只有读取和会话管理权限。
- POST /actions 角色可提交 `{"tick":3,"action":"move","location_id":"cafe"}` 或 `{"tick":3,"action":"rest"}`、`{"tick":3,"action":"work"}`，返回 `{"status":"queued"}`。每个已观察 tick 仅接受一条，下次推进时进入原裁决链，排队不保证行动成功。无输入时该人不作 AI 决策，进行中的物理活动仍由世界推进。
- POST /interventions 仅导演，`{"event_type":"power_outage","location_id":"cafe","duration_ticks":3}` 或 shutdown，返回 `{"status":"queued"}`。复用受信任导演的服务和世界锁。
- POST /heartbeat 续期，返回 `{"ttl_seconds":60}`。DELETE /sessions/current 释放，返回 `{"status":"released"}`。释放或 60 秒无续期后下一 tick 恢复 AI，未执行输入作废。按真实时间计，读取不续期。
- 401 缺凭据、过期或跨运行，403 身份无权，404 未启用或找不到运行/人物/地点，409 争用、过期 tick 或重复提交，422 无效参数。验收覆盖角色越权、绕读旧接口、双接管、跨运行、手动与调度执行、释放/断线、回滚、6/12/30 人旧版与受保护流程。新增私有会话表不参与检查点复制，不改旧世界快照格式。

## INT-018 现场调查、同地问话与位置（P1）

后端提供，主线对接 UE。沿用 INT-017 授权、锁、租约和每 tick 一条行动。GET /api/runs/{run_id}/play/view 增量示例：

```json
{"tick":4,"role":"truman","agent_id":"a","pending":false,"agents":[{"id":"a","name":"楚门","location_id":"office","position_meters":[1.0,0.0,2.0]},{"id":"b","name":"同事","location_id":"office"}],"locations":[{"id":"office","name":"办公室","x":1,"y":2,"position_meters":[1.0,0.0,2.0]}],"clues":[{"id":"<线索ID>","title":"现场停电","detail":"灯光熄灭，设备没有供电。","location_id":"office"}],"feedback":"调查完成，发现现场停电。"}
```

- 坐标为世界米制 [x, 高度, z]。角色位置只加在 agents 里的本人，移动按当前路线进度，驻留按地点锚点，无法定位为 null。地图 x/y 为旧地点平面坐标，优先使用 position_meters。在途者不参与同地问话。旧客户端忽略新增字段，旧服务缺字段时按空数组、空文本和无坐标处理。
- POST /play/actions 新增 `{"tick":3,"action":"investigate"}` 和 `{"tick":4,"action":"ask","agent_id":"b"}`，agent_id 仅为问话对象。沿用 queued 回执，推进后读 feedback 及本人 clues。仅楚门和居民可操作。目标非同地、本人、跨运行或在途统一 409，不披露身份；参数不符 422。观察者及导演无角色线索。
- 以推进开始时的现场有效停电或封闭为依据，调查记录亲历，问话按同地居民的信任决定告知或保留。没有证据不得虚构原因。只向本人返回近期线索及最近调查反馈，禁止原始指令、干预者、内部信任值或私人记忆。验收覆盖无异常、到场、过期恢复、协助/隐瞒、越权、重复与分支隔离。

## INT-019 居民生活与空间交互

沿用 INT-017 租约和 INT-018 证据。以下路径相对 `/play`。仅受控本人可见新增个人字段。

- `GET view` 增加 `profile`（name、job、cash、energy、hunger、social、schedule），`reply` 文本、`nearby_ids` 和 `can_investigate`。需求为 0–100，cash 单位为分。clues 带 source、tick 和同事件的本人笔记 related_ids。
- `POST position` 提交 tick、position_meters 三元组，返回校准后 position_meters。频率与仿真步长解耦，不消耗行动。换人、在途或纠正时以宿主回读为准。
- `POST actions` 支持 ask（agent_id，可选本人 clue_id）、talk（agent_id、text）、buy（按当前地点）、share（agent_id、clue_id）。沿用每步一次和 queued 回执。禁止日志记录问话正文、身份令牌或私有记忆。
- 接管目标仅来自宿主的本局名单，角色端仅获得必要的公开名字与 ID。旧存档字段缺失时不得伪造余额、证词或交易结果。

## INT-020 交互与世界行动

继承 INT-019。GET view 增加本人 history 列表（id、tick、agent_id、name、text、reply），relations 列表（id、summary），inventory 字符串列表。POST actions 复用 talk 和已有动作，增加 gift（agent_id）、take、use、sit、brew。action 表示一次请求，回执与执行结果分开显示。交谈按服务端顺序展示，不将正文写入遥测。非本人视图清空私人内容。涉及资源变化时后端复核场所、所有权、余额及重复提交。

POST /play/environment 仅导演可提交当前 tick 和 clear、cloudy、rain 或 restock。GET view 的 weather 是公开场景状态，补给仅重置当天已领取的免费样品。工作台只在导演租约有效时开启，退出销毁指令文件。公开事件摘要与私人交谈分离。

场景通过公开地点和受控角色定位设施。UE 发送动作编号，宿主按角色和目标校验后提交。旧存档没有数据时展示空状态。

## INT-021 Windows 试玩版

主线维护玩家入口、UE 菜单与引导、设置、集成和录制。性能窗口负责 Shipping 启动路径、构建隔离及包内运行检查。智能体窗口负责离线存档管理与升级前备份，只在宿主关闭、持有独占锁时替换本地数据。存档管理封装为包内独立工具，由主线接入。沿用 Play API 和身份隔离，缺少上次游玩记录时优先观察最近创建的可用世界，不下发私人记忆。

验收覆盖旧版读档、损坏或占用拒绝、备份恢复、主菜单进入世界、退出后继续、发行包校验及实录。

## INT-022 启动与操作体验

主线在存档锁和升级保护完成后并行启动首屏与本地服务，按菜单展示时的 ID 校验选档。智能体窗口负责交谈反馈和离开，性能窗口负责场景初始化、遮挡与镜头。沿用 Play API、存档格式和 ready / choice 回执。以独立客户端的菜单可见、进镇可操作和再次启动读档为验收点。

## INT-023 AI 试玩

[分工与文件约定](../product/FEATURE_AI_PLAYTEST.md#文件约定-int-023)。只消费已有事件，不修改 Play API 或存档。

## INT-024 住宅、外出与续谈

- 已接入可选的 `room_id`。后端区分户内与公共地点，同楼不同户不自动相遇或旁听。UE 室内只呈现所选房间，缺失时沿用地点视图。[跨日复核](INTEGRATION_TESTING.md#跨日四组阶段结果)需分开统计住宅和公共地点。
- 出门、赴约、散步与交谈沿用现有动作。借助公开的移动或事件编号核对起点、到达和话题来源，避免把路过当成履约。共享字段通过契约导出、旧快照、现场交互和 UE 离屏回放验收。
- 主线维护 Make 入口、UE 和[跨日实验](../experiments/AGENT_TRIALS.md#跨日对照方案)，后端工作树负责模拟和计费。实验目录与游戏存档、旧账本相互独立。

## INT-025 离线社会行为基准

主线维护 `make town-benchmark` 和 CI，后端负责同一快照下的三组赴约、记忆核对和社交统计。以正常赴约为对照，分别检查持续停电改约和短停电恢复。只输出汇总，禁止模型调用和写入玩家数据库。已有实验命令、UE 契约与存档保持兼容。

## INT-026 居民续谈与营业授权复议

后端沿用公开 speech、town_issue 和现有议题列表，主线维护 Make 离线对照和汇总。普通居民只能向同房、同场的原交谈对象续谈，不公开个人记忆。新镇在延时表决通过后记录完整营业窗口，在职雇员可提出逐小时缩短营业时间，经全体过半才生效。保留历次表决，旧档不追补观察记录，原延时提案的模型票不能用于复议。覆盖存取、分支隔离、维持和撤回、停电、失败与重复执行。

## INT-027 五日自然重逢与营业复议

主线用 `continuity` 计划注册两个新种子 307、311，各走五日离线日程，不安排重逢或客流。后端从公开帧统计次日同场、旧话题续谈、对话中断及营业复议。沿用原有报告和独立审计入口，旧场次缺失的证据不得推算为新行为。只导出汇总，不改变运行快照或玩家存档。

## INT-028 延时班表和实际供应

后端只在已有营业复议机制的小镇中调整次日班表，沿用现有雇佣、出勤、库存和交易检查。没有可服务柜台的完整时段不能用来证明没有需求。主线复核固定场景和自由运行的区别。旧镇没有复议记录时不补造排班，公开契约不变。

## INT-029 混合模型与工作中断

主线用 `hybrid-baseline` 固定种子 211、223 和五日时长，每个种子各跑一次混合与离线模式。两场混合运行共用 2 美元预算，回退场次单列。后端核对工作与交谈的竞争、延时服务和跨日提案，主线保留对照结果与验证命令。只使用虚构居民，保持存档、公开契约与已有批次不变。
