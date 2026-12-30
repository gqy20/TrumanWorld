# UE 5.9 自动化

已有 Windows 包可直接看[小镇操作指南](../operations/TOWN_DEMO.md)。以下步骤用于从源码构建、导入资产与运行引擎测试。

Windows x64，预编译 UE 5.9、Visual Studio C++ x64、Windows SDK、Python 3.13。无需启动后端、数据库或 LLM。所有命令从仓库根执行。关闭此工程的编辑器后串行运行，避免地图、DLL 和日志被占用。不要在沙盒生成目录中保存手工资产。

```powershell
make ue-check
```

用 `make ue-test-guide` 在临时世界离屏跑新手引导。导演发起停电后改选地点，等待原地点恢复供电，再切到楚门追问居民、接管居民并返回导演工作台。核对请求 ID、地点、恢复步数、交谈回复和身份顺序。

用 `make ue-benchmark INSIGHTS=1 RESOLUTION=1920x1080 QUALITY=high FPS=60` 采集 CPU、GPU、文件与帧事件。用 Unreal Insights 打开 `unreal/TrumanWorldUE/Saved/Automation/runs/<run-id>/town.utrace`。单次约 300 MB，包含本机路径。默认关闭追踪，帧率验收单独跑无追踪基准。

用 `make ue-test-retry` 离屏复现交谈冲突。临时世界内先正常问候，再用过期步数发起追问。UE 检查另一位居民的输入框为空，切回原对象模拟回车。验收要求 HTTP 200 → 409 → 200，且两条回复分别匹配首次问候和重发请求。正式客户端不注入冲突，不自动重发。

用 `make ue-benchmark RESOLUTION=1920x1080 QUALITY=high FPS=60` 从导演身份开始，在临时世界跑 30 人离屏路线，跳过菜单与录像。结束后查看 `play.metrics.engine.phases` 中各阶段的帧率、P95 和最长帧耗时，`engine.gc` 记录回收次数和最大耗时。按 `TW_TOUR_STEP` 划分操作区间，不能单凭时间重合判定卡顿原因。将目标换成 `ue-showcase` 可对照开启录制的小镇段。两次使用独立新档，居民行为可能不同。

导览在 `TW_TOUR_TIMEOUT stage=13` 停住时，核对 `play.walk` 的状态码和 `play.view.onsite` 的离场、返回顺序。UE 发送位置后会等桥接处理完上一笔，再发送下一笔。慢响应期间限制领先距离。松键后发完终点就停止同步，忽略站立微调，期间再次按键仍会保留新位置。

`UnrealEditor-Cmd.exe` 在 `-NullRHI` 和 `-RenderOffscreen` 下跳过可选的 `AllToolsets`、`ConsoleVariables`，避免 UE 5.9 多用户插件的时间字段检查偶发失败。交互编辑器和独立游戏保留原配置。自动化必须包含 `Waypoint` 测试成功记录。

日常增量编译用 `make ue-build`，游戏验收用 `make ue-showcase`。自动查找常见的 `Epic Games/UE_5.9`、`EPIC/UE_5.9` 安装目录；自定义路径可在当前 PowerShell 会话指定 `$env:UE_ROOT = 'G:\EPIC\UE_5.9'`，不要包含末尾的 Engine。各阶段按行输出 JSON，失败返回非零退出码。常规阶段超时为 15 分钟，首次加载着色器可能较慢。

## 居民 AI 实验

默认 `offline`。下面第一条不联网，后三条会调用付费模型。根目录本机 `.env` 需配置 `TRUMANWORLD_LLM_API_KEY`、`TRUMANWORLD_LLM_BASE_URL=https://api.commandcode.ai/provider` 和 `TRUMANWORLD_LLM_MODEL=deepseek/deepseek-v4.1-flash`。自由对话会发送玩家输入和近期话题，请只使用虚构内容。

```powershell
make town-trial AI_TRIAL=example
make town-trial AI_TRIAL=example AI_MODE=hybrid
make ue-ai-check AI_TRIAL=example AI_MODE=hybrid
make ue-ai-play AI_TRIAL=example AI_MODE=hybrid
```

- 6 名核心居民参与计划和决策，24 名普通居民执行日程。`hybrid` 在周期或社交机会触发咨询，同一居民行动决策至少相隔 6 步。`full` 去掉该频率限制。行走、履行指令、结算仍由本地处理。只有身处咖啡馆时，行动决策才会向模型提供该店价格和库存。
- `town-trial` 额外咨询经营与投票选项。实验从 06:00 开始，`AI_STEPS` 按世界时钟每 5 分钟计一步。可选 1、24（默认）、288（一天）、312（含次晨两小时）和 1440（五天）。夜间跳步，生成的快照会少于时钟步数。次日计划在 06:00 之后的第一次推进中写入。进入睡眠时段前，先走完在途移动和活动。即将跳过睡眠时，空闲居民直接休息，导演指令仍按原流程处理。
- 对照时用同一 `AI_TRIAL`、`AI_SEED` 和 `AI_STEPS` 分别跑 `offline`、`hybrid`。例如 `make town-trial AI_TRIAL=example AI_SEED=73 AI_STEPS=312`，再加 `AI_MODE=hybrid` 复跑。22:00 反思可选休息、社交或散步作为次日偏好。次晨仅传递这项偏好，保留上班和通勤时段。
- 结果位于 `build/town-ai/<实验名>/isolated/<模式>-<步数>.json`。非默认种子在文件名末尾加 `-seed<种子>`，默认 42。已有结果不会覆盖。`memories` 统计实际写入的计划和反思，`days` 按每日 06:00 分段统计工作、发言、对话与销售。至少两人发言才计入 `two_way`。每帧核对营业余额，金额单位为分。
- `dialogue` 按全程对话编号去重。`three_plus` 是至少三句的双向交谈。相同发言者对同一对象在同一地点再次开场计入 `repeat_opportunities`，与上次开场完全相同的次数见 `repeat_starts`。`usage.overrides` 统计模型对本地提议的改动，如 `talk->talk` 表示仍是交谈。
- `action_outcomes` 只统计改变动作类型的建议。`receipts` 另区分换人、改词、散步、访友、具体活动。按居民核对下一帧的当步公开事件，交谈匹配对象，移动匹配目的地，活动匹配类型和地点。另计原句相同的 `verbatim`、倾听、偶遇、其他动作。移动或活动开始后按同一编号核对完成。访友到达后一小时内分别核对与目标人物说上话、同一会话双方发言。
- `ue-ai-play` 从楚门视角开始，存档按实验名和模式隔离。`ue-ai-check` 使用临时世界，付费模式在恢复供电后发出饮品问题，核对模型原文与返回给玩家的回复，事件 `play.model_reply` 仅记录请求标识与步数。事件追问和行动承诺走本地规则。
- 同一实验目录共用 `budget.jsonl`，按请求上限预留，累计最多 5 美元，不自动重试。`town-trial` 可用 `AI_BUDGET_USD=3` 将本次运行适用的累计预留上限调低（1–5 的整数，含同一账本已有预留）。运行结束看 `usage.json` 的累计统计和 `last_session`。缺少用量的请求仅计预留，估算不等于账单。更换实验名会另开预算，需另行确认。保留账本，不要并发运行同一付费实验。
- `prior_reflections_used` 只统计读到昨晚偏好且通过校验的次日计划，`prior_focus_scheduled` 统计其中真正排入该活动的计划。查看 `memories` 的 `focus` 汇总，`observed` 只计计划写入后本人在对应时段的公开休息、发言或散步赴约记录，每人每天至多计一次。散步计带约定编号的重逢，或同一人主动散步后有同一移动编号和目的地的到达。通勤和拜访不计。匹配不能证明因果或全程完成。

### 离线社会行为基准

只需 Python 3.13、uv 和 GNU Make 4.4。在仓库根目录运行，首次同步依赖需要联网。

```sh
make doctor
make backend-install
make town-benchmark-view
make town-benchmark
```

最后两条命令任选其一。`town-benchmark-view` 在终端显示分组结果，投票图中每格代表一位居民。`town-benchmark` 输出同一套实验的 JSON。两者都使用内存 SQLite 和启发式决策，忽略批次、模型与付费选项。不保存世界、私人记忆、提示词或原始对话。已有玩家存档和研究账本均不参与。

- `morning` 核对两人从对方听到的话能否按来源找回、是否保留同一份公开邀约、是否记住昨日共同话题。每项分母为两人。
- `branches` 从同一份清晨快照分支。出发和到达取两位居民中较晚的一步。会面需有同一邀约下的公开发言、双方到场和履约记录。`fulfilled_recalled` 核对履约后双方决策缓存中的日期、对象、地点和时间。延迟相对正常组计算。
- `knowledge` 是独立的受控工作消息实验。固定信任关系，核对亲历、转述、禁止回传、同一来源经多条路径送达时不增强信念，以及上游转述转为私密后下游无法继续引用。

- `reunion` 固定昨晚的公开问答和次日见面条件。分别关闭普通居民话题记忆、关闭第三句回应、启用两项规则。核对交替发言、是否重提旧话题、是否接完三句，以及双方对彼此的信任值增量之和。
- `late_hours` 从同一份延时授权分支，控制店员到岗和顾客到店。核对两晚的柜台结算、提前打烊票数、读档后的营业时间和下次 21 点的实际成交。
- `staffing` 从同一份授权另开分支，按一小时一步推进，让居民自行通勤和值班。检查次日 21 点普通店员的公开工作和工资记录，以及实际计入的观察晚数。

[赴约](INTEGRATION_TESTING.md#离线社会行为基准-int-025)与[续谈和复议](INTEGRATION_TESTING.md#续谈与营业复议-int-026)由 `make engineering-test` 回归。单例适合查行为变化，跨种子比较见下方批量实验。

### 多种子共用预算

`make town-trial AI_STUDY=paired AI_TRIAL=before-11 AI_SEED=11 AI_STEPS=1440 AI_BUDGET_USD=10` 默认离线。增加 `AI_MODE=hybrid` 才会付费。每组每个种子使用独立的 `AI_TRIAL`，全组固定同一个 `AI_STUDY`。结果在 `build/town-ai/studies/<研究名>/<实验名>/`。

只有指定研究名的定步实验共用 `budget.sqlite`，首次付费运行固定上限（1–10 美元的整数）。每次发送前按输入字节、额外余量和最大输出预留。收到可校验的用量后，按[高峰标价](https://commandcode.ai/models/deepseek-v4-1-flash)计入 `budget.used`，单位为十亿分之一美元。无用量、进程中断均保留整笔预留。禁止删除、替换或并发复制活动账本。`reserved_usd` 为逐次预留总额，可能超过上限。`estimated_usd` 按请求开始时段的标价估算，未扣会员折扣。实际费用以平台为准。

共享预算的批量实验对响应最多等 25 秒。连续三次临时失败后暂停 4 分钟，用下一次新决策探测恢复，不重发已计费的请求。探测仍失败、鉴权失败或 HTTP 429 会停止该场后续咨询。查看 `cooldowns` 和 `skipped`，已回退的世界单列。

[跨日对照](../experiments/AGENT_TRIALS.md#跨日对照方案)使用 `before-11`、`after-11`、`blind-11`、`offline-11` 和 `full-11` 这类组名。编号与 `AI_SEED` 一致。`AI_FOCUS=blind` 仅关闭传给次晨规划模型的隔夜提示，保留反思和事后核对。默认 `AI_FOCUS=on`。

全部停止后用 `make town-report AI_STUDY=研究名` 在本地核账。输出 `requests.csv`（脱敏用量）、`actions.csv`（新版采用的行动对应的请求和公开事件编号）、`seeds.csv`（分子、分母、文件摘要）和 `report.json`（汇总、缺失与配对差）。CSV 金额为十亿分之一美元。请求摘要来自服务端响应标识，只用于查重，不能代替供应商账单。不要分享原始数据库、记忆、快照或账本。

若已保存第 1440 步但缺少汇总，报告按 `frames_only` 标记，只复核公开事件和用量。未保存的决策字段留空，该场不进入配对比较。

### 批量实验

从仓库根目录执行。以下例子运行三个离线世界，最多两个并发，每个只推进一步，结束时自动生成报告。再次试跑请换一个新的研究名。

```sh
make town-plan AI_STUDY=demo01 AI_PLAN=smoke
make town-batch AI_STUDY=demo01 AI_PLAN=smoke
make town-status AI_STUDY=demo01
make town-budget AI_STUDY=demo01
make town-audit AI_STUDY=demo01
```

研究名 `AI_STUDY` 决定存档和共享预算。方案名 `AI_PLAN` 对应 [experiments](../../experiments/) 下的 TOML，默认读上次保存的方案，首次使用时默认与研究同名。批次记录 Git 版本、模型、步数、种子、分组、并发和美元上限。续跑同一方案时校验版本和配置。每场的 `run.log` 与数据保存在同一目录。

- **预览**　`make town-plan AI_STUDY=crossday-v2` 只读。含付费组的批次和续跑默认只预览，必须在命令行显式加 `AI_PAID=1` 才执行。批量预算从方案读取，显式传入 `AI_BUDGET_USD` 时必须与方案一致。单场 `town-trial` 仍由 `AI_MODE` 控制收费。
- **五日小样本**　`make town-plan AI_STUDY=hybrid-baseline` 预览种子 211 和 223 的混合、离线四镇对照。两场混合共用 2 美元上限。复测时换用新研究名并保留 `AI_PLAN=hybrid-baseline`，先预览再决定是否付费。每个新研究有独立账本和上限。比较两个版本时分别核账，按种子和模式对齐。
- **分组**　`before` 只读取历史记录。主组、`crossday-stress` 和 `crossday-replication` 应沿用同一个研究名，以 `town-resume AI_PLAN=方案名` 切换到不重叠的场次，共用原预算。新建研究会建立另一份预算。
- **暂停**　`make town-stop AI_STUDY=demo01` 停止派发，正在运行的世界会继续完成并可能产生费用。若某场结束时发现预算不足或网络熔断导致咨询跳过，自动暂停派发。关闭终端会丢失内存中的模拟状态。
- **恢复**　`make town-resume AI_STUDY=demo01` 只派发未启动场次。进程号与启动时间不符标为 `interrupted`，旧空锁标为 `locked`。已有目录不重用，未结算请求保留预留。
- **阶段报告**　`make town-report town-audit AI_STUDY=crossday-v2 AI_PARTIAL=1` 写入并检查 `partial/`，跳过持锁场次，单列未匹配笔数和金额。全部退出后去掉 `AI_PARTIAL` 生成和核对正式报告。审计检查源文件摘要、请求用量、行动编号和配对统计。计划类别列使用 `focus_` 前缀，避免与即时行动回执重名。

#### 从同场到第三句

已有阶段报告时，直接运行 `make town-audit AI_STUDY=crossday-v2 AI_PARTIAL=1` 查看核验后的配对均值。首次生成或统计口径更新时先运行 `make town-report AI_STUDY=crossday-v2 AI_PARTIAL=1`。正式报告去掉 `AI_PARTIAL=1`。主组和复核组分开显示，`n` 是该项有效配对数，箭头从对照组指向实验组，括号内为后者减前者，`pp` 表示百分点。无有效配对的指标不打印，缺失种子保留在报告中。

完整五日世界的 `seeds.csv` 为每个世界记录四个计数。`contacts` 是两名静止居民在同一地点、同一房间连续同场的段数，换日、跳帧、移动或分开会结束一段。`opened` 要求本段有带会话编号的定向发言，`answered` 要求对方在后续步同一会话回复，`third_turn` 还要求首位说话人再接一句。同一段各阶段最多各计一次，滚动窗口中的旧发言不重复计入。

`left_before_reply` 和 `left_before_third` 分别要求开口或回复后的下一帧就结束同场，且当天没有跳帧。换日、同场保持数步后才离开都不计。`reopened` 表示同一对居民连续同场期间用了多个会话编号，每段最多计一次。它们是可观察的现象，不能据此断定交谈中断的原因。

**五日独立样本**　使用[离线计划](../../experiments/continuity.toml)，已有同名实验时换一个新的 `AI_STUDY`。两场各 1440 步，只用本机。已有场次仅更新统计时只运行最后两条命令。

```sh
make town-plan AI_STUDY=continuity-v2 AI_PLAN=continuity
make town-batch AI_STUDY=continuity-v2 AI_PLAN=continuity
make town-report AI_STUDY=continuity-v2
make town-audit AI_STUDY=continuity-v2
```

未纳入原配对方案的五日 `offline-种子` 样本保留为 `separate`，审计按场展示，不参加配对均值。核对以下两组公开证据。

- `topic_pairs → reunited → revisited → topic_answers → topic_completed` 以一对居民和一个日期为单位。同一会话只有这两人且双方都在同场时说过话，其中有公开话题，才计入分母。只取有完整次日的样本。次日先查同场，再查相同话题的固定问句、对应答复和回应。后两句须在同一会话按步交替。只看两名普通居民时，前三项对应 `ordinary_pairs`、`ordinary_reunited` 和 `ordinary_revisited`。
- `keyword_revisited → keyword_replies → keyword_third` 共用上述重逢分母，包含固定问答。次日发言同时提到“昨天”和昨日话题词才计入，排除两条固定赴约台词。随后两句只要求双方在同一会话、同场、同日按步交替，不能据此断言回应切题或记忆正确。原有 `continued` 和 `replied` 仍保留。
- 行动菜单里，`resume` 可续谈双方昨天的共同话题，`invite` 可约可信熟人明早去广场，`report` 可转述有依据的工作线索或说明尚待核实。菜单不发送私人记忆。只有偏离默认决定且出现对应公开事件才产生回执，包含仅更换措辞。审计显示的每条回执成本为全场行动请求的时段估算总额除以回执数，包含未采纳的行动请求，不含规划、反思及公共议题。零回执或有未结算预留时不估算。
- `late_windows` 统计延时后末小时有 12 帧的晚数。`late_staffed_slots` 是至少有一名在职店员实际工作的步数，`late_full_shifts` 是 12 步均有店员工作的晚数。`late_unstaffed` 为全程未见在职店员工作，`late_no_visitors` 为全程未见非店员静止在场，`late_stockout` 为至少一步开始时库存为零，三项可以重叠。`late_sales` 取已服务笔数增量。公开帧不显示未交付的预订，不能单靠这些计数判定哪晚满足复议资格。
- `reviews`、`shortened`、`reviews_rejected` 分别统计复议次数、通过和否决次数，进行中的复议只计入第一项。`model_motions` 和 `model_review_votes` 只统计标记为模型来源的公开复议提案和投票，分别核对有效的 `petition`、`review_vote` 响应数。旧报告中否决次数与预算预留曾共用 `retained`。新报告将此列留给未结算金额，旧批次用 `make town-report town-audit AI_STUDY=研究名` 从原始数据重算。
- `late_listening_slots` 是末小时没有店员工作、同时有在职店员在店内聆听的步数。多人同时听只计一步。公开事件不能证明店员当时原本打算做什么。

`report.json` 比较同场段数和相邻阶段转化率的配对差，分母为零时单列缺失种子。`outside_` 排除两栋住宅，适合跨分户版本比较。旧帧缺少房号时只能按当时的地点粒度统计。同场不保证居民看见对方或愿意交流。原有 `three_plus` 仍统计三句以上双向会话，与这里按同场段统计的交替发言口径不同。

每个 `three_plus` 会话按公开发言顺序只归入以下一类。住宅外使用相同的 `outside_` 前缀。审计核对四项之和以及同场各阶段计数的递减关系。

| 字段 | 统计方法 |
|---|---|
| `unaddressed` | 有发言缺少说话人或接收人，或发给自己 |
| `multiparty` | 其余会话中，说话人和接收人合计至少三人 |
| `single_switch` | 两人只换过一次说话人，如甲、乙、乙 |
| `alternating` | 两人至少换过两次说话人，如甲、乙、甲 |

会话分类按会话编号统计，允许一段同场包含多次会话。公开记录无法证明答话内容切题。

## 人物生成前置条件

安装 uv、同步 backend 项目环境及 Blender 5.2。CLI 优先使用 `BLENDER` 指定的完整 exe 路径，其次查找 `.tools/blender/blender.exe` 和用户目录 `.local/bin/blender-5.2*/blender.exe`。`characters` 只写入 Saved/Automation/characters 和生成资产目录，不改动旧 Godot 模型或 LFS 指针。首次创建沙盒先执行 check。

排查角色问题时按 `TW_BLENDER_START/OK → TW_CHARACTER_BEGIN → TW_CHARACTER_ASSETS → TW_CLIP → TW_ANIMATION → TW_PLAYBACK` 查找同一角色。Blender 与引擎各有原始日志；前者核对 ID，后者核对网格数、动作名、时长和骨架。每名角色独立骨架，未假设不同角色可直接共享 UE Skeleton。运行时抽测的播放时间是定位验证，不是逐帧动画质量评分。

## 单步排查

用 `uv run --project backend --no-sync python tools/unreal/ue.py <命令>` 单独执行。`check` 顺序执行前十项，失败即停。下列路径相对 `unreal/TrumanWorldUE/`。

|命令|完成条件|
|---|---|
|`doctor`|检查引擎、VS 编译器、UBT 与 Win64 SDK；实际兼容性由 build 验证|
|`build`|构建 TrumanWorldUEEditor Win64 Development，最多 3 个并行任务。随后执行 `resident_tree.py` 编译并保存 `/Game/Generated/Automation/ST_Resident`，检查 `TW_RESIDENT_TREE_READY`|
|`import`|刷新资产清单并用 Interchange 导入 Web 静态 GLB，写入 `Saved/Automation/models.json`|
|`characters`|调用已有 Blender 角色构建器，按骨架合并并检查角色与动作，输出 `Saved/Automation/characters.json`|
|`generate`|独立 Python Commandlet 重建 `/Game/Generated/Automation/Sandbox` 和两个基础体材质实例，再加载检查|
|`inspect`|另起进程读取已保存关卡，校验标签、几何体位置、网格与材质，导出 `Saved/Automation/world.json`；不生成资产|
|`test`|以 `-game -NullRHI` 运行 `TrumanWorld.` 下的测试。Sandbox 检查标签、碰撞、机位与窄路让行，Interaction.StationClaims 检查资源竞争、工位与道具归还，LiveEnvelope 检查版本、运行隔离和时步回退|
|`capture`|使用 `-RenderOffscreen` 离屏渲染，固定机位请求截图后退出，检查 `Saved/Automation/runs/<ID>/Sandbox.png` 为新 PNG；需要桌面及 GPU|
|`snapshot`|读取 narrative_world 快照，在空关卡中运行时生成地点、道路和居民，输出 `Saved/Automation/runs/<ID>/Snapshot.png`|
|`replay`|以合成相遇脚本驱动同一批 Actor 多帧移动，内部连跑两次并逐字节比对 `replay-final.json`，每次输出三张 `Replay*.png`；详见下方 M2.1|
|`assets`|仅盘点三类资产，写入 `Saved/Automation/assets.json`，不启动编辑器|
|`run`|以同一机位打开独立游戏窗口，关闭窗口后返回；不是打包版|
|`tripo`|只读余额与 dry-run，或在本地登记已有任务。|
|`pbr`|验证本地静态 GLB，导入、重载预览关卡并截图。|
|`live`|只读观察一个真实 Run，需传 `--run-id UUID`。独立命令，不包含在 check 中。|
| `tour` | 在 `lod` 后对比三组咖啡馆渲染指标。独立命令，需要图形设备。 |
|`logs`|读取最新的 `events.jsonl`，用 `logs --run-id <ID>` 指定历史执行|

## 模型来源与导入边界

- `tools/unreal/catalog.py` 扫描 Web、Godot 与 Blender 目录。Web 复用 GLB 根节点的 `extras.assetId`，其他文件以仓库相对路径索引。LFS 指针显示为 `lfs_pointer`，不能作为模型加载。源文件重建见 [资产管线](ASSET_PIPELINE.md)，重建不等同于恢复原始 LFS 对象。
- `import` 仅用于受信任的 `frontend/public/world` 顶点色静态 GLB（+Z 朝前、三角形、无外部缓冲和贴图）。不是任意下载模型的通用导入器。每个文件使用唯一文件名，合并为一个原生 Static Mesh，统一使用 `M_VertexColor`。盒碰撞是展示代理，不适用于可进入的建筑。不要将外部模型直接放入此目录。
- 首次运行或清空 Saved 后必须先 `import` 再 `generate`；`check` 自动包含这两步。重导覆盖专用目录中的同名资产，不删除旧资产。`models.json` 映射 ID 到 UE 对象路径；`world.json` 是使用这些资产的关卡实例，不是资产总表。

## 修改与复验

- 编辑 `Content/Python/sandbox.py` 的 `SHAPES` 修改布局（位置单位厘米，缩放相对引擎基础体）。住宅、咖啡馆和橡树由 `PLACEMENTS` 指定资产 ID、底面中心 X/Y 和展示高度（厘米）。按包围盒等比缩放，正面朝向道路。Alice 与 Bob 使用骨骼角色，验证 idle、walk、talk 及暂停恢复。使用 Actor Tag 而非自动生成对象名。新增对象时同步更新 C++ 测试。
- 重新执行 `generate`、`inspect`、`test` 和 `capture`。检查截图与 JSON，不能把进程正常退出等同于画面正确。重复生成时比较 `world.json`，不要求 `.umap` 二进制一致。
- `Content/Generated/Automation` 为可覆盖、可重建的保留目录。手工地图放在其他目录，用 Git LFS 管理。编辑器默认打开引擎 Entry 空地图，生成后可在内容浏览器打开 `Generated/Automation/Sandbox`。
- 调整 C++ 后从 `build` 开始。CLI 的失败路径可用 `make ue-tools-test` 单独测试。不要并发执行多个命令写同一结果；失败后不要将上一次成功的 JSON 或截图当成新证据。
- 当前只验证静态沙盒，不提供实时世界同步、AI 决策、寻路或打包。编辑器脚本不进入游戏逻辑。

## AI 排错顺序

每次调用的首行输出 `run` 和 `trace`。`Saved/Automation/runs/<UTC-ID>/` 保留本轮的 `events.jsonl` 和各子进程独立的 `.log`，失败重试不会覆盖上一轮。先从 `step.failed` 找阶段和异常堆栈，再看 `process.end` 的退出码、缺少的成功标记、耗时、警告数和首批错误行号。根据 `detail` 中的 `TW_` 标记查资产 ID、Actor、相机与截图请求，最后按行号回查原始日志。错误级别的 UE 诊断即使进程返回 0 也会阻止验收。

打包版启动器首行打印运行目录。检查 `run.end.ok` 判断启动及截图等验收步骤是否完成。按 `process.end.warning_sources` 查看每类警告的次数，`first_warnings` 保留各类首条消息和行号。若引擎崩溃，`process.crash` 另存首条断言或致命错误的行号、消息和最多六帧调用栈，不受首四条普通错误的限制。完整调用栈见原始日志。

Live 从 `TW_LIVE_BEGIN` 开始关联当前请求，包括 `TW_LIVE_APPLIED` 之前产生的预约和路径。按 `simulation_run_id`、`request_id`、`agent_id` 查同一居民的执行记录。StateTree 的 `interaction_id` 对应活动、移动或会话，镜头的 `event_id` 对应公开事件。两者不能互换。

`process.end.ok` 表示子进程和所需标记通过检查。还需单独核对 `routes_ok`。其中 `route_blocks` 统计阻塞日志条数，包含重试，`unresolved_routes` 保留每名尚未重新规划成功的居民最近一次失败。只走到门廊的 `partial=1` 不算恢复。重新取得完整路线并不保证已经到达，实际到达和使用应查 `TW_ARRIVED`、`TW_OCCUPIED` 与 `TW_USE`。

运行日志只在本地保存，不传完整环境变量或账户信息。原始工具输出和路径可能包含本机信息，分享前检查脱敏。历史日志按需手工清理；场景清单和截图是最新结果，不应拿来证明历史运行。

## M2.0：从快照运行

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py snapshot --fixture tools/unreal/fixtures/narrative.json
```

默认样本来自隔离 SQLite 的 FastAPI 测试客户端：创建默认 run 后 GET `/api/runs/{id}/world`，取 tick 0，仅保留渲染所需字段并将 run UUID 统一替换为 fixture。可传入同版本本地完整响应，不需要启动实时服务。使用前先运行 check 构建模型、动作和材质。入口读取 `scenarios/narrative_world/map/world-map.json`，核对 map_id 与 content_hash，按入口节点关联地点，不能将快照中的网格 x/y 直接当米。

`tools/unreal/snapshot.py` 将米制 (x,y,z) 转成 UE 厘米 (-z,x,y)×100，写 `Saved/Automation/runs/<ID>/scene.json`。C++ 在 Entry 关卡加载该计划，按角色骨架检查动画。单帧模式下运动状态选择步行动作，暂停时停止动画，未知表现回退 idle。重合角色横向排开，建筑统一退让 215 cm。道路边缘和外围树带只用于展示，逻辑坐标不回写后端。

海滨公寓使用 `home.row`，镇中公寓按地图地点 ID `bachelor-apt` 使用 `home.central`。商场、广场分别使用 `mall.harbor` 和 `civic.clock`。模型来自前端 `pnpm assets:world`，UE 下依次执行 `ue.py import`、`ue.py characters`、`ue.py snapshot`。新居民使用原有 14 骨骼和 18 段动作。精细 Alice 的导入方法见[样板说明](../references/characters/alice/README.md)。

运行 UE Python Commandlet 脚本 `Content/Python/town_review.py` 生成 `/Game/Generated/Automation/Previews/Residents` 和 `HarborStreet`。传入 `-TWAliceSample` 可在居民对照中使用精细 Alice。街景按展示顺序并排摆放七处外观，实际位置以 snapshot 为准。

在仓库根目录用 `node frontend/scripts/generate-world-assets.mjs` 重建七处建筑、橡树和灯柱花坛。依次运行 `make ue-import`、`make ue-build` 和 `make ue-snapshot` 查看实际路网及六名居民。旧清单缺少 garden.lantern 时仍使用简易道路。花坛与滨水围栏按当前叙事地图摆放，修改地图时需复核入口。在已有精制角色清单的环境中给 town_review.py 传入 `-TWStudioCast` 可生成 StudioStreet，专门对照 Alice、Truman 和店铺的比例。

[咖啡馆](../references/streetscape/cafe.png)与[住宅](../references/streetscape/home.png)为外观样板参考。运行 `ue.py pbr --glb <咖啡馆模型路径>` 校验贴图和网格。向同一出图脚本传入 `-TWStudioCast -TWCafeSample=<pbr 运行 ID>`，会单独生成 StudioCafe。相机、人物和灯光与 StudioStreet 一致，咖啡馆按 320 cm 总高放置。检查门高、入口位置和朝向后再决定是否替换正式模型。

先查 `snapshot.plan` 的 simulation_run、tick、实体数，再按同一 ID 对照 `TW_ENTITY`（输入坐标和资产）、`TW_PRESENT`（显示坐标）、`TW_POSE`（动作和播放状态）、`TW_MATERIAL`（建筑材质）。`TW_SNAPSHOT_READY` 的角色、地点、道路计数必须与输入一致。加载失败时检查最后一个实体、生成资源和地图版本。原始用户快照只在本地使用，不提交带人物资料或对话的快照。

## M2.1：多帧回放

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py replay
```

基于 narrative fixture 合成相遇脚本（海湾路双人行道：Alice 东行、Bob 西行，t=3s 相遇转暂停交谈，t=8s 保持，t=11s 恢复通行互相经过，t=14s 各自到达转 idle；其余四名居民保持真实初始位置）。`tools/unreal/replay.py` 的校验：回放秒从 0 严格递增、tick 严格递增、Run/路网/地点/居民集合不变、两端都暂停时位移 >0.1cm 判错（从暂停帧恢复移动合法）、速度 >10m/s 记 warning、`paused` 且 activity=talk 保持交谈动画、移动段朝向由 UE 位移向量 `atan2(dY,dX)` 推导并回写出发帧。

C++ 以 30Hz 按回放秒线性插值位置，跨帧精确落位并输出 `TW_FRAME_APPLIED` 与逐居民 `TW_AGENT_POSITION`；动作变化记 `TW_AGENT_TRANSITION`，播放状态翻转记 `TW_ANIMATION_CHANGED`，落位偏差 >1cm 记 Error 级 `TW_POSITION_DRIFT`（会阻断验收）。回放 Actor 关闭碰撞保证确定性。命令内部连续执行两次回放并逐字节比较 `Saved/Automation/runs/<ID>/replay{1,2}/replay-final.json`，不一致即失败；在 1.5s / 9s / 13.5s 采样 `Replay000-002.png`。回放秒独立于仿真 tick 与引擎帧率。

演示数据是合成的（日志 `source=synthetic_encounter`），禁止当作真实历史引用；接入真实回放时替换为同 run 连续快照序列即可，校验逻辑不变。排错先看 `replay.plan` 事件的帧数/时长/告警，再按同一 ID 对照 `TW_AGENT_POSITION → TW_AGENT_TRANSITION → TW_FRAME_APPLIED`。

## M2.15 运行证据与排错

请通过 CLI 启动。它创建独占目录并传入 `-TWEvidence=<ID>`。快照与回放计划分别为 `scene.json`、`replay-scene.json`。每次回放退出后把本轮终态和三张图移入 `replay1/` 或 `replay2/`，失败时检查运行根目录中的未归档文件。资产目录和生成清单仍共享，避免并发重建资产。

1. 运行中查看 `Get-Content <trace> -Wait`。每约 10 秒检查 `process.health` 的日志字节数、行数和最近应用 tick。心跳只能证明采集器仍在工作。
2. 按 `component` 分开两次执行。检查 `process.end.applied_ticks` 是否与计划逐项相等；按 `warning_sources` 定位重复告警。错误行、缺失标记、超时或非零退出均阻断验收。
3. 终态逐居民检查 clip 名称及位置误差 ≤0.01 cm，再比较两次终态字节。截图检查固定文件名、PNG 签名与结束块；构图和动作仍需查看图片。两次终态相同不代表中间轨迹一致。

字段与保留约定见 [可观测性规范](../operations/OBSERVABILITY.md#ue-自动化)。

## UE 与后端协作契约

先从仓库根运行 `make contracts-check`。并行分工、共享结构、样例和变更清单见[联调入口](../../contracts/README.md)。

分工沿用[多智能体世界架构](AGENT_WORLD_ARCHITECTURE.md#51-关联标识)。后端维护仿真、认知、资源归属和已提交的世界状态。UE 侧维护 [快照投影](../../tools/unreal/snapshot.py)、[Live 桥接](../../tools/unreal/live.py)、资产、动画、镜头、运行日志和打包验收。UE 本地避让、候位、拿杯或卡住均不改变仿真结果。

| 边界 | 现有约定 |
|---|---|
| 后端到桥接 | 只读 `GET /api/runs/{run_id}/world`。用 `run.id` 绑定世界，校验 `scenario_id`、`map_id`、`map_content_hash`，按运行内 `agent_id` 关联居民。人物模板键仅用于选资产 |
| 桥接到 UE | 由桥接按需投影到 `live.json`。新字段按白名单选取，不透传整份响应、私人记忆、推理记录或模型提示。后端无需了解骨架、动画名和 UE 坐标 |
| 日志关联 | 后端 `run_id` 对应 UE 的 `simulation_run_id`，仿真步对应 `tick`。本机启动标识 `automation_run_id` 独立。每次轮询生成 `X-Request-ID`，有回显时记录 `request_id_match`。它只用于排障，不能用作身份校验 |
| 决策追踪 | `event_id` 标识公开事件，`interaction_id` 标识当前活动、移动、会话或动作事件。未来如需 `decision_id` 或 `source_event_id`，先由后端提供明确的公开关联，缺失时保持未知，禁止用相邻时步推断。模型 `trace_id` 不等于 HTTP 请求号 |

**变更顺序**　双方先约定字段含义、单位、可空性和旧客户端行为。后端维护 API 与真实响应测试，UE 侧同步 [样例](../../tools/unreal/fixtures/narrative.json)、投影、消费代码和测试。新增可选字段应允许旧快照继续运行。更换字段含义或删除字段前先验证兼容迁移。当前没有独立的世界快照版本协商，日志 `schema_version` 只描述日志结构。

联调时在仓库根目录执行 `make contracts-check ue-tools-test`。涉及动态表现时，还应让 Win64 Live 消费真实快照，核对下列事件。

- 按同一 `simulation_run_id` 和 `request_id` 查找 `live.received`、`live.published`、`TW_LIVE_BEGIN`、`TW_LIVE_APPLIED` 和 `live.acknowledged`。重复投影只接收，不发布。文件删除表示已消费，人物到达要另查 `TW_ARRIVED`。确认事件的 `recovered=true` 表示本次重连的完整投影已消费。
- 本地 `live.json` 通过 `live_version=1` 标识桥接到 UE 的协议，与后端 API 和日志版本分别演进。兼容未标版本的旧投影。UE 在修改场景前校验版本、运行、地图、时步和播放状态，拒绝原因查 `TW_LIVE_REJECTED`。
- 首次网络失败查 `live.fetch_failed`，拒绝响应查 `live.rejected` 的 `stage`、`http_status` 和 `error_type`。已发布但 UE 未确认查 `live.ack_timeout`，沿用原请求号和时步。连接中断查 `live.disconnected`。

## M2.2 实时观察

先用 `check` 构建客户端和资产。启动后端，在控制台选择 narrative_world 的 Run，复制其 UUID。以下命令在仓库根目录的 PowerShell 运行。

```powershell
$runId = Read-Host "仿真 Run UUID"
uv run --project backend --no-sync python tools/unreal/ue.py live --run-id $runId
# 离屏验收，首帧消费后计时，结束时保存 Live.png
uv run --project backend --no-sync python tools/unreal/ue.py live --run-id $runId --duration 30
```

默认 `--api http://127.0.0.1:18080/api`。观察已有 Run 时桥接只发 GET，不启动或推进仿真。交互模式关闭窗口即可退出，切换 Run 时退出并用新 UUID 重启。CLI 和 UE 需在同机运行，当前不支持需凭据的后端。[Win64 Live 演示](../operations/TOWN_DEMO.md)也使用该桥接，本地自主演示脚本另行创建临时后端与 Run。

- Python 每约一秒请求一次世界快照，沿用 snapshot 投影与本地角色清单。只将表现数据原子发布到本轮 `live.json`。UE 应用成功后删除该文件，消费前不覆盖。首帧等待上限 120 秒，之后每帧 15 秒。
- 完全重复的投影只记接收事件。同 tick 的状态、倍速或成员变化仍会应用。首次加载按快照落位，之后按[居民寻路与动作过渡](#居民寻路与动作过渡)追踪最新位置。全局暂停冻结动画，单人移动暂停仍可交谈。
- 首帧遇到网络错误、429 或 5xx 时，依次等待 1、2、4 秒重试，仍不成功则退出。建连后网络错误、429、5xx 或旧帧触发过期提示并保留画面，按 1/2/4/8 秒退避。恢复后重发完整投影。Run、地图哈希、路网、地点或资产不兼容时终止。离屏计时结束仍断线判失败。
- 在 Web 暂停、调整倍速、恢复，并短时中断连接。按 request_id 核对 `live.received` 与 `TW_LIVE_APPLIED`，按 tick 和 agent_id 核对动画。检查 `TW_LIVE_CONNECTION` 的 stale 从 1 恢复到 0。静止的 Run 也可通过离屏截图检查，验收世界推进时须另确认 tick 增长。

排障时检查本次 `live.log`。若前一次 CLI 异常终止且其 UE 仍在运行，按进程命令行的 `-TWEvidence=<ID>` 确认归属，在对应的运行目录创建空文件 `stop` 请求该实例截图并退出。多个编辑器实例可能争用插件监听端口，不要忽略错误日志。

## M2.3A 只读计划和候选缓存

在仓库根目录运行。以下命令独立于 `check`。使用已登录的 Tripo CLI（cn profile），只调用 `balance` 和 `make --dry-run`，不上传、不提交、不扣费。图片优先；省略参考图目录时用 `art/prompts/style.yml` 的 `prop_3d` 模板做文本预检。

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py tripo --budget 200
uv run --project backend --no-sync python tools/unreal/ue.py tripo --references ./refs
```

[海湾路首批参考图](../../art/references/harbor/README.md)可直接用 `--references art/references/harbor/selected` 预检。若有同名子目录，优先使用其中的 front、left、back、right PNG，正面必需，另选至少一面，尺寸一致。CLI 校验视角键，默认 face_limit=25000。没有子目录时读取单图。

参考目录包含 `coffee_machine.png`、`cup.png`、`chair.png`、`plant.png`、`tv.png`。每件预留 30 积分，仅为工程基线。计划按已登记成本加未覆盖道具的预估成本检查总上限 200，另查当前可用余额。实际提交前重新核价。每轮在运行目录保存单件 dry-run 输出和 `plan.json`，未完成时可重跑。

已有任务通过下面的命令登记，UUID 和实际扣费取自任务回执。第一次可省略 `--glb`，拿到结果后用相同参数补录。登记只写本地账本，不核实云端归属。缺模型的任务标为 pending，不重复规划；失败或无效模型仍保留已发生成本。重复 UUID 不能改变道具、费用或已绑定文件的内容。

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py tripo --prop cup --task-id $taskId --credits 30 --glb ./cup.glb
```

`Saved/Automation/tripo/tasks.db` 与同目录的 SHA-256 命名 GLB 是本机持久缓存。保留账本，缓存损坏时用原任务与相同 GLB 重新登记。候选通过源文件校验后仍须单独运行 B。

## M2.3B 本地 PBR 验收

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py pbr
uv run --project backend --no-sync python tools/unreal/ue.py pbr --glb ./cup.glb
```

默认用本地生成的棋盘格校准块，包含底色和金属度／粗糙度贴图。仅接收自包含的静态 GLB 2.0 三角网格，最大 64 MiB、10 万三角形、8 个材质槽、16 张内嵌 PNG/JPEG，每边 ≤2048 像素，每个材质需 UV0 和底色贴图。不支持骨骼、动画、外部引用或必需的扩展。导入后检查 UV、材质和实际连接的贴图，包围盒最大半边须在 0.1–5000 cm。仅预览 Actor 缩放，原始模型单位不改。

查看本轮 `candidate.glb`、`pbr.json`、`imported.json` 和 `PBR.png`。预览在独立 UE 进程重载，校验分辨率和非空画面；美术质量仍需看图。资产进入 `/Game/Generated/Automation/PBR/`，关卡在 `Previews/`，同内容重用路径。不改原有顶点色模型清单，也不自动放入实时世界。

## M2.3C 国内 Studio 登录验证

[国内站使用条款](https://www.tripo3d.com/terms) 第 4.6 条限制以自动化或程序化方式提取数据或输出。这里只验证登录入口和浏览器会话保持，不抓取余额、轮询任务或自动下载模型。按第 1.4.4 条，若购买页将 Web 和 API 积分分开管理，两者不能互抵。不要用 CLI 余额推算网页额度。

在 Windows PowerShell 使用独立 Chrome 配置。浏览器配置和 Playwright 快照留在本机用户目录，不复制到仓库。

```powershell
$dir = Join-Path $env:LOCALAPPDATA TrumanWorldStudio
New-Item -ItemType Directory -Force $dir | Out-Null
Push-Location $dir
playwright-cli -s=twcn open https://studio.tripo3d.com/ --headed --browser=chrome "--profile=$dir\profile"
Pop-Location
```

关闭可能出现的活动弹窗，选择「注册/登录」，由本人微信或验证码登录。确认登录后执行 `playwright-cli -s=twcn close`，重跑上面的命令，目视确认无需再次登录才算通过。验证期间不上传、不点生成。后续如手动导出 GLB，可直接使用 M2.3B 本地验收。

### 本地批量复验

在仓库根目录执行。下列两个命令只读本地 GLB，不调用 Studio。输入目录应独立保存，清理 Saved 前先备份。

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py compare --folder unreal/TrumanWorldUE/Saved/Automation/coffee_ABCD
uv run --project backend --no-sync python tools/unreal/ue.py cafe --folder unreal/TrumanWorldUE/Saved/Automation/HarborCafe
```

- compare 按 A、B、C、D 顺序读取同名 GLB，统一展示高度，输出 Front.png 和 Reverse.png。A 为 H3.5，B、C 为 P2.0 三角面，D 为 P2.0 四边面导出的三角网格。此次三角面数分别为 24078、5100、9818、10036。
- cafe 读取 coffee_machine、cup、plant、chair、tv 同名 GLB。使用估算高度（厘米）摆放，输出 Cafe.png 和 Counter.png。预览关卡位于 /Game/Generated/Automation/Previews/，复跑覆盖同名生成关卡。不要在其中手工保存正式内容。
- 文件名来自资产核对结果，不能按下载顺序指派。可选 studio.json 用资产名索引，每项含 task（UUID）、credits（非负整数）和 sha256。输入哈希不符或同批模型重复时停止。每次运行在 Saved/Automation/runs 下保留 batch.json、每项的 GLB 副本、导入报告和两张 1920×1080 截图。截图仍需目视检查朝向、遮挡和材质。
- 兼容性检查仅覆盖官方压缩包元数据。Studio Unreal Bridge v1.0.4 的 UE5.9 Win64 模块与本机 BuildId 同为 61469031。Blender Bridge v1.1.0 声明最低 4.1，本机为 5.2.0 LTS。当前工作流无需安装插件。

### 道具减面与 LOD

同一份 cafe 输入目录可在本地重建五件道具的传统静态网格 LOD。使用 Blender 5.2，可用环境变量 `BLENDER` 指向 blender.exe。

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py lod --folder unreal/TrumanWorldUE/Saved/Automation/HarborCafe
```

仅针对这批单网格、单材质、UV0 的静态 GLB。原件保留；Blender 从原件分别减面，合并位置重合的顶点、回投法线并复用原图。LOD0 目标为咖啡机 12000、杯子 1500、椅子 5000、盆栽 4000、电视 8000 个三角面，后两级目标为一半和四分之一。改变预算后须检查杯身条纹、叶片轮廓与细杆。

首批杯子在减面后有绿带拉伸，脚本按该 GLB 的 SHA-256 匹配专用 UV 修正，将杯身高度映射到原图的连续色带。替换杯子或重新导出后不会自动套用这套坐标，需要重新检查。

UE 在 `/Game/Generated/Automation/LOD/` 单独导入关闭 Nanite 的原版与优化版，避免把 Nanite 回退网格当作 LOD0。使用报告中的 Level0 资产，内含三个级别，共用一个原始 PBR 材质槽。屏幕尺寸阈值 1.0、0.22、0.08 是咖啡馆预览初值。命令会重建同名预览地图。

每次运行的 `lods.json` 记录文件哈希及导出面数，`ue-lods.json` 记录 UE 读回面数、资产路径及切换阈值。LodGrid.png 按行固定原版和各级别。Cafe / CafeLOD、Counter / CounterLOD 分别为同机位原版及自动选择 LOD 的场景。离屏静帧用于目视验收，实际帧耗时需另做目标硬件测试。

## 咖啡馆性能对照

先执行 `build` 和 `lod`，再运行 `uv run --project backend --no-sync python tools/unreal/ue.py tour`。命令会为 CafeLOD 中的生成材质保存实例化支持标记。每组独立启动 UE，在 1920×1080 离屏关闭垂直同步，预热 120 帧后沿全景到柜台的路线采样 360 帧。采样结束后另取五个机位截图。运行目录保留逐帧 CSV、日志、PNG 与 `tour.json`。若出现实例化材质回退，整轮作废。

RTX 4060 Laptop GPU（8188 MiB）单轮结果如下。帧间隔由游戏线程计时，GPU 耗时、绘制调用和纹理分配来自 RHI。最后一列为另行以 `nvidia-smi` 每 500 毫秒采集的整卡占用，按各组 READY 至 DONE 窗口取中位数，包含其他进程。

| 组别 | 帧间隔中位 / P95 (ms) | GPU 中位 (ms) | 绘制调用中位 | 纹理中位 (MiB) | 整卡中位 (MiB) |
|---|---:|---:|---:|---:|---:|
| baseline 原布局 | 5.90 / 6.80 | 5.68 | 112 | 341 | 674 |
| ism 同网格同材质合批 | 5.96 / 6.66 | 5.71 | 98 | 351 | 658 |
| lean 合批并设置 r.Streaming.MipBias 1 | 6.00 / 6.74 | 5.73 | 98 | 351 | 658 |

实例化将 281 个重复对象合为 14 批，绘制调用减少 12.5%。五个机位未发现明显轮廓突变或柜台遮挡，抽样无法排除帧间闪烁。帧耗时差异较小，贴图偏移没有额外节省显存，保留默认贴图。结果只适用于这个预览场景。

## 咖啡馆街区接入

在完成角色、街区和 LOD 导入后，用本机 `lod` 输出的运行目录名替换下方变量。省略 `--lod-run` 仍使用全街区剖面，默认检查不依赖本地 Tripo 资产。

```powershell
$lod = "20261225T170627-312798Z"
uv run --project backend --no-sync python tools/unreal/ue.py snapshot --lod-run $lod
uv run --project backend --no-sync python tools/unreal/ue.py live --lod-run $lod --run-id $runId --duration 30
```

按地点类型只替换咖啡馆。入口来自 `cafe.entrance`，两张椅子对应 `cafe.seating`，两处排队位和一个服务位对应 `cafe.counter`。最近的两个逻辑槽位仅相距约 33 cm，室内采用独立显示偏移，保留原始逻辑坐标。UE 不写回仿真。

- 从 `object_states.occupant_agent_ids` 同步 Smart Object 占用。换人时先释放旧槽位，再占用新槽位。候队名单只决定空闲排队位的展示。检查 `TW_SLOT`、`TW_OCCUPIED` 和 `TW_RELEASE`。
- 静态快照将坐姿固定到动画末帧。入口用半径 32 cm、半高 88 cm 的胶囊体双向扫掠，并验证柜台阻挡。检查 `TW_CAFE_CLEARANCE`。
- 满员、进出与换座用受控快照序列验证。真实 Run 单独检查 `TW_LIVE_APPLIED` 的 tick、请求 ID 和居民数，短时观察可能没有自然换座。

## 居民寻路与动作过渡

运行 `build` 后使用 `live`。从街区观察时可省略 `--lod-run`。本地咖啡馆验收沿用上节变量。

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py live --run-id $runId --lod-run $lod --duration 20 --film
```

`--film` 仅支持 1 至 60 秒的离屏观察。运行目录下的 `Motion0000.png` 起为连续画面，每秒最多 15 张。同步截图会降低帧率，合成时应按实际时间间隔播放。性能测试请关闭录制。

在上述命令追加 `--alice-sample --portrait` 可跟拍 Alice 上半身。镜头使用固定世界方向，建议让人物面向入口，在空旷处检查手指、杯口和手机边缘。镜头不会改写居民活动。复验时依次供给 `idle → drink → phone → think → surprised → queue → talk → idle` 的 visual_state，清空移动状态和座位占用，避免寻路或槽位覆盖动作。

1. UE 使用建筑和家具在地面的投影构造障碍。更新目的地时先检查直线，在需要绕行时用 Dijkstra 搜索可见拐点。桌子、墙、柜台按角色半径 32 cm 留出间距。出发和到达所用的椅子允许靠近。查看 `TW_PATH` 的 segments 和 `TW_ARRIVED` 的位置。
2. 居民以每仿真秒 145 cm 行走，按每周期 104 cm 驱动步态，转身限速 360 度/秒。不同动作在 0.2 秒内混合骨骼姿态。坐下和起身分别正放、倒放坐姿片段，身体同步下移或上移 32 cm。用 `TW_MOTION` 核对动作切换。
3. 跳帧时从当前画面位置重新规划。移动速度有限，画面可能滞后于后端。室外无法规划时记录 `TW_PATH_BLOCKED`，等待后续快照重试。居民可局部避让，狭窄处可能需要等待。历史 `replay` 仍使用原来的确定性插值。
