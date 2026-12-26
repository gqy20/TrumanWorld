# Changelog

> 所有重要变更将记录在此文件中

格式参考：[Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)

---

## [Unreleased]

### Added
- 合入智能体 E6 与 F1–F7.6。支持七日与三十日社交对照、检查点分支、意图回放、目标选择、受阻改约、来源校验和参数审核。默认启发式策略 K 使用多对象选择、关系维护和自主拜访，精细重复衰减与全部消息统一评分保留为实验。详见[实验记录](docs/engineering/AGENT_WORLD_ARCHITECTURE.md)和[联调验收](docs/engineering/INTEGRATION_TESTING.md)。无新增迁移和公开接口。
- UE Demo 增加[整体验收](docs/operations/TOWN_DEMO.md#demo-整体验收)。便携包内置独立显卡检测入口，保存实际渲染设备、驱动、蒙皮、性能和截图。Live 记录包版本、进程内存和公开行为字段，新增长测、断线恢复与六名居民行为核对工具。
- UE P3.6 新增 [Win64 便携发行与导演性能验收](docs/operations/TOWN_DEMO.md#win64-便携包和冷启动验证)。导出带内容版本的 ZIP 和 SHA-256 摘要，安装前后校验清单。基准工具逐进程核对居民蒙皮、启动时间、帧间隔、GPU 时间和独立的 Live 轮询记录。
- 自由导演和 Live 根据窗口比例扩展视野。界面按 DPI 统一计算文字、布局和鼠标坐标，地图标记共用投影矩阵。加入按钮越界、点击遮挡和面板拖拽穿透检查。
- UE P3.4 导演工作台支持查看最近 32 条关停和停电记录、居民反应与确认撤销。已有运行默认只读，可显式授权本机控制。新增按运行和请求 ID 持久去重的本地账本。撤销接口不需要数据库迁移。
- UE P3.5 支持暂停、单步、继续和 0.25 至 8 倍速。剧情时间线保留本次连接观察到的最近 128 条公开事件，可按交谈、行程或人物筛选并跳到实时镜头。详见[操作与验收](docs/operations/TOWN_DEMO.md#时间剧情与干预)。
- 集成智能体 E1–E5，支持居民自主邀请、基于见闻的转述、技能学习和次日会面。临时关店和停电在运行锁内原子提交，生效期间的等价重试不延长限制。
- UE P3.3 新增可互相跳转的居民与地点详情，按真实 ID 展示公开职业、位置、对话和在场居民。导演工作台可在隔离 Live 小镇提交临时关闭或停电，分开展示受理回执与地点状态。离线与已有运行保持只读。操作见[小镇演示手册](docs/operations/TOWN_DEMO.md)。
- [UE 中文导演视角](docs/operations/TOWN_DEMO.md#中文导演视角)提供世界状态、居民与地点列表、动态面板、八个镜头入口和鼠标操作。新增 `snapshot --studio-cast --director-check` 离屏验收，保存全景、人物跟随和咖啡馆截图。
- 新增 [项目缓存管理](docs/operations/TOWN_DEMO.md#查看和清理缓存)。支持容量统计、按保留天数预览和清理、录制合成及校验后回收。开发版 UE 录制、临时文件和 Zen 数据默认放在项目盘。
- 合入智能体 A–D 阶段。按运行冻结场景和种子，隔离记忆可见性，统一手动与调度推进的事务边界。新增决策诊断、技能授权、信念修订和跨天承诺记录。升级前备份数据库，执行 Alembic 迁移至 `20261226_000002`，详见[智能体架构](docs/engineering/AGENT_WORLD_ARCHITECTURE.md)。
- UE P2 根据现有道路、地块和入口推导后街建筑、人行道与路边花带。六种室内按用途调整通道宽度，同步生成家具、避障区和可达候位点，切镜时注销或恢复非交互装饰组件。
- 居民共享已加载的模型和动作资源。按镜头距离调整骨骼 LOD、姿态更新频率与密集场景远景投影，保留行为和寻路更新。新增 6、48、120 人渲染基线及运行内存采样，操作见[演示手册](docs/operations/TOWN_DEMO.md#p2-多档负载与联调)。
- Win64 Development 包新增图形启动器和当前用户安装入口，支持离线演示、自由导演和 Live 连接。联调脚本可用独立工作树的后端和隔离的临时数据库复测重连。
- 新增[后端与 UE 联调契约](contracts/README.md)，通过 `make contracts-check` 检查真实世界响应、动作别名、交互中断、断线恢复与跨端日志。
- UE Live 按需保留六处室内，切镜后继续执行后台动作和工位占用。居民可跨楼行走、窄路退让、使用打印机和商场结账商品，中断时归还道具。倾听、阅读和候位增加头部与表情动作。
- 自动导演按当前帧选择居民和房间，延续同一会话的近期公开对白，并检查静态遮挡。`Tab` 切换跟拍，`8` 恢复自动摄影，`H` 开关 HUD。
- Live 增加首帧重试、本地协议检查、快照消费确认和断线恢复验收。新增六房间并发测试，操作见[演示手册](docs/operations/TOWN_DEMO.md)。
- UE Live 为每位居民运行独立的 StateTree。遇到新事件、路线受阻或座位变化时，在接近、入座、执行、起身、等待和空闲之间切换。
- 六处室内接入 Smart Objects，居民可预约工位、候位、到达后使用并释放。咖啡杯和打印纸随交互移动。新增医院和商场剖面，支持通过门口连续进出，`Ctrl+5` 和 `Ctrl+6` 可直接查看。
- narrative_world 把关系、近期事件和活动目标用于本地决策，支持从相约、赴约到入座喝咖啡和上班的连续行为。Live 桥接传递意图、事件和资源 ID，便于核对后端决策与 UE 动作。
- Live 自动镜头会跟随正在使用已分配道具的居民。室外路径与室内家具分开计算，门外等候点避开台阶和相邻建筑，降低多人离场时折返堵门的风险。
- 小镇增加本地自主运行入口 `tools/unreal/LiveDemo.cmd`。Live 镜头跟踪关联的公开事件并显示对白。离线编排加入住宅和咖啡馆的出入门轨迹，窗边喝咖啡改为拿起桌上的杯子再放回。
- 六位居民分别校正握杯和持手机姿势，说话时增加闭口停顿。离线演示加入换景淡场、室内镜头缓推和坐姿阅读。住宅、公寓、办公室接入 Live 分区停电，夜间远海降低重复高光。
- Live 导演按咖啡馆停电、关店和居民活动自动选镜，支持手动接管、固定机位和停复电灯光联动。六名居民增加表情、点头、手指姿势和动作过渡，四间室内调整家具尺度、陈设与照明，海面降低远处碎光。
- [海滨小镇演示](docs/operations/TOWN_DEMO.md) 新增 Win64 Development 独立包构建和启动脚本。离线版用 23 个镜头展示从早到晚的生活，默认 10 分钟。导演模式支持八种镜头，Live 通过 Python 桥接后端并显示世界时间、时步和连接状态。
- 全镇加入住宅、公寓、咖啡馆和办公室四个室内剖面、可切换的门与活动点。外景增加码头、船只、街景、摊位、街区建筑与植被，支持昼夜光照、夜灯和晴阴切换。
- 六名居民加入行走避让、排队、对话朝向和活动动作衔接。Web 导演控制台支持[定向邀请、临时关店和停电](docs/operations/DEMO_INTERVENTIONS.md)，由后端模拟处理。
- [模型生产清单](art/tripo/narrative_world/demo/README.md) 记录参考图、任务、积分、源文件哈希及三档减面预算。UE 每批导入最多四件，校验成功后保存进度，支持中断续跑。
- UE 正式小镇加入海岸松、花树、滨海花草和礁石，使用三档 LOD。新增动态浪线、波纹反射及栈桥近景机位。
- UE 小镇接入五张无缝地表贴图，草地、沥青和石材按实际尺寸平铺。调整全镇日照角度和明暗层次，保留原有取景与曝光。
- UE 小镇新增分层沙滩、潮线、礁石、草斑、分缝步道与住宅花圃。后街补入五栋背景楼和两处市集摊位，保留原有七个剧情地点。新增全岛、住宅庭院、海岸和后街四个快照机位。
- UE 小镇更新橡树、花灌木、路灯和长椅，新增邮箱、停放的自行车与复古汽车。七件街景资产均使用三档 LOD。
- [七处精制建筑](docs/references/streetscape/README.md) 接入 UE 小镇，支持 Blender 三档减面、PBR 材质与自动 LOD 切换。
- 微缩街区补齐店铺雨篷、住宅百叶窗、花坛路灯、滨水长椅与木栈台。StudioCafe 可复用精制街景镜头检查外部咖啡馆模型。
- 七处建筑补充圆角、分格窗与分层屋顶等细节。UE 小镇新增路缘、过街线、广场铺装、灯柱花坛和滨水步道，精制居民可在 StudioStreet 中对照建筑尺度。
- [微缩小镇精制居民](docs/references/characters/README.md) 新增五份四视图和 Studio 模型处理流程。UE 快照和实时观察可用 `--studio-cast` 预览六位精制角色。
- 港湾商场、镇中公寓、广场钟楼有了独立外观。UE 全镇视图新增道路边缘、外围树带和补光。
- 更新六位居民的轻量模型、服装、面部和待机姿势，新增 UE 街景与居民对照关卡。Alice 精细样板仍需显式启用。
- [Alice 微缩小镇样板](docs/references/characters/alice/README.md) 提供三版概念图、C 版四视图与 Blender 动作映射脚本。在 UE 快照或实时模式使用 `--alice-sample` 可单独预览新角色。
- Alice 近景模型从 99,002 减至 44,000 个三角面，UE 生成三个远景层级。修正转身侧倾、手臂朝向和默认闭眼，加入眨眼、微笑与说话口型。
- Alice 样板新增握杯和接电话动作、呼吸与头部转动、疑惑、惊讶和皱眉。调整支撑脚角度、骨盆起伏和到达减速，支持 `--film --alice-sample --portrait` 近景录制。
- UE5 M3 的 [居民寻路与动作过渡](docs/engineering/UNREAL_AUTOMATION.md#居民寻路与动作过渡) 已接入实时观察。居民绕开静态障碍，按移动距离驱动步态，在步行、坐下、起身和到达动作间混合切换。可用 `live --duration 20 --film` 录制离屏序列。
- UE5 M2.4 的 [咖啡馆街区接入](docs/engineering/UNREAL_AUTOMATION.md#咖啡馆街区接入) 支持在快照与实时观察中用 `--lod-run` 启用五件道具和五个 Smart Object 槽位。后端决定占用，UE 负责展示、释放与入口碰撞检查。
- UE5 M2.3E 新增 [咖啡馆性能对照](docs/engineering/UNREAL_AUTOMATION.md#咖啡馆性能对照)。`tour` 记录三组固定路线的逐帧指标与同机位截图。实例化减少了绘制调用，未观察到降低贴图等级带来的额外显存收益。
- UE5 M2.3D 新增 [Blender 减面与 UE LOD 对照](docs/engineering/UNREAL_AUTOMATION.md#道具减面与-lod)。五件道具各生成三级网格，复用原始 PBR 贴图。关闭 Nanite 后校验 UE 读回面数、材质与 UV，输出固定级别对照图及咖啡馆双机位前后截图。每件各取一份，原版共 122,998 个三角面，LOD0、LOD1、LOD2 分别为 30,498、15,248、7,622。
- UE5 M2.3C 新增 [咖啡机四组对照和咖啡馆独立预览](docs/engineering/UNREAL_AUTOMATION.md#本地批量复验)。`compare` 与 `cafe` 支持本地 GLB 校验、批内去重及可选 Studio 任务记录核对。五件 H3.5 道具合计 300 Studio 积分，另三组 P2.0 对照共 145 分，含两次试用。
- 动态规则 M1–M2 增加提案、覆盖规则和审计记录的生命周期管理。按 run 合并生效规则，裁决结果包含 `matched_overlay_ids`，支持过期、撤销与事务回滚。
- 动态规则 M3 接入 `propose_rule`、tick 内提案持久化、重复提案限制、导演审核日志及查询、审核、激活和撤销 API。自动审核和 LLM 审核可分别配置。模型不可用时存在自动批准的回退路径，高风险分流仍待验收。
- 新增独立发行构建，支持 PyInstaller 启动器、SQLite 初始化和 FastAPI 托管静态前端。应用内设置可配置模型提供商、密钥、服务地址、模型和 tick 间隔。
- 新增基于 COPY 的 PostgreSQL 实例间数据迁移脚本。
- UE5 M2.3A/B 支持 Tripo 只读预算计划、任务与候选缓存，以及本地带贴图 GLB 的导入检查和独立渲染预览。
- UE5 M2.2 实时观察。用 `uv run --project backend --no-sync python tools/unreal/ue.py live --run-id UUID` 接入真实世界，支持断线恢复、同 tick 暂停及倍速更新、请求追踪和限时离屏验收。
- UE5 M2.15 工程加固。快照和回放证据迁入 `Saved/Automation/runs/<ID>/`，逐次校验帧序列、计划终态与截图。运行中增量记录引擎事件、进程心跳和告警来源。
- UE5 客户端 M2.1 多帧回放：`tools/unreal/replay.py` 从 narrative fixture 合成相遇脚本并做帧序列校验（回放秒/tick 严格递增、Run/路网/地点/居民集合不变、两端暂停位移判错、速度超限告警、暂停交谈保持动画、移动朝向按位移推导）；C++ 侧 30Hz 按回放秒插值同一批 Actor，跨帧精确落位，动作/播放状态变化与落位偏差全程 `TW_` 诊断（偏差 >1cm 为 Error 级阻断）；`ue.py replay` 内部连跑两次逐字节比对最终状态保证确定性，并在 1.5/9/13.5s 采样三张截图；快照与回放共用 BuildWorld 构建路径
- UE5 三维世界客户端线（Phase 12 立项，分支 `feat/ue-world-runtime`）：M0–M2.0 落地——`unreal/TrumanWorldUE` C++ 工程 + `tools/unreal/ue.py` 九阶段自动化 CLI（doctor/build/import/characters/generate/inspect/test/capture/snapshot）；Interchange 导入 5 个 Web GLB 为原生 StaticMesh（顶点色 + 盒碰撞）；Blender 5.2 生成 6 名骨骼角色并按骨架合并导入、108 段动画逐段校验、运行时播放/暂停/恢复抽测；FastAPI 测试客户端采集 narrative_world tick0 快照经 `snapshot.py` 投影（米→厘米轴映射、入口关联、重合偏移、地图版本拒载）后由 C++ 运行时在空关卡生成 7 地点/15 路段/6 居民并离屏截图；日志体系按 run 归档 `events.jsonl` 结构化事件（`TW_` 标记按 ID 贯穿 Blender→导入→场景→运行时），错误级行即使退出码 0 也判失败；后端契约测试锁定 UE fixture；新增 [UNREAL_AUTOMATION.md](docs/engineering/UNREAL_AUTOMATION.md) 与 [UNREAL_AI_NATIVE_WORKFLOW.md](docs/engineering/UNREAL_AI_NATIVE_WORKFLOW.md)
- 对象经济系统 M2（资产与市场，后端）：`assets` / `market_listings` 表 + 迁移（PG17 双向验证）；`list_asset` / `cancel_listing` / `buy_listing` 三个确定性动作进 resolver（owner / open / 余额校验全在代码侧，LLM 只出意图与报价，同 tick 抢购先到先得）；`MarketPersistence` 在 tick 事务内结算（买方→卖方 ledger 转账 reason=purchase、所有权转移、listing 成交记录，排在消费结算之前保证余额与裁决一致，memories 失败整体回滚有测试）；购房更新 `Agent.home_location_id` 锚点并派生 housing_security（买方 1.0 / 卖方售出自住房 0.5 过渡值）；拥有车辆使移动速度 ×(1+speed_bonus)；`market_summary`（我的资产/现金 + 在售 top5 + 近期成交 top3）注入决策上下文 + prompt"市场"提示段 + system.md 经济决策规则；world.yml `assets:` 内容层 seed（narrative_world 预埋不对称：楚门的海滨公寓、无主镇中公寓、bob 的轿车）；`GET /runs/{run_id}/market` 端点；市场事件进 importance 表（buy_listing 0.72）与标准 allowed_actions；run 删除同步清理；被拒事件 `_rejected` 后缀自动联动情感/需求层
- 心智模型需求层 N2（决策上下文注入）：`derive_mental_state_summary` 扩展 `dominant_need` / `dominant_need_satisfaction` / `need_pressure`（仅当 needs 数据存在时注入，旧 run 摘要不变），reactor 与日界 planner / reflector 经同一派生入口自动携带；决策 prompt"当前心理状态"提示段新增"最迫切需求"行（匮乏时附加行为倾向说明）；system.md 认知规则补需求条款（持续匮乏提高对应行动优先级，背景倾向而非强制指令）
- 心智模型需求层 N1（Mental State Phase 1.2，`docs/product/FEATURE_NEEDS.md`）：`Agent.status["mental_state"]["needs"]` 5 维马斯洛满足度（零迁移）——慢衰减（半衰期以游戏日计）制造匮乏 + 目标逼近式有界满足（正向 α 单 tick 上限 0.5，情感层饱和教训直接适用）+ 匮乏事件直接扣减；衰减率受经济事实**只读**调制（food_security / housing_security / 现金缓冲 / suspended 雇佣，单次批量查询，封顶 ×2）；并入既有 `apply_mental_state` 事务链（两条 tick 路径自动继承），`capabilities.needs` 独立门控（关闭时保留既有数据不推进），seed 默认基线 0.7 + `initial.yml` 覆盖；`dominant_need` 派生（并列按马斯洛层次取低层）；衰减率/满足强度为回放校准前初值
- 心智模型需求层（Mental State Phase 1.2）范围评审完成并立项 Phase 10：`docs/product/FEATURE_NEEDS.md` 落地设计稿（5 维马斯洛慢衰减 + 有界满足 + 经济事实只读调制、dominant_need 注入既有 self_mental_state 摘要、N1–N3 分阶段），经济 M2 启动前置解除
- 对象经济系统 Phase 9 立项：`docs/product/FEATURE_ECONOMY.md` 落地设计稿（账本 / 资产 / 市场 / 企业四层，M1–M4 分阶段交付），roadmap 登记 Phase 9，BACKLOG 与 WORLD_RULE_SYSTEM 内容层交叉引用接线
- 经济账本 M1：`ledger_entries` 表（整数分、双账户 from/to、reason/ref 溯源、只追加），所有现金流动改为转账语义——工资 `system:external → agent`、消费 `agent → system:external`、初始资金 `seed_capital` 入账；`AgentEconomicState.cash`(Float) 迁移为 `cash_cents`(Integer)，`cash` 保留为 float 投影 property，API 零改动
- 账本 settled 语义：agent 付款方按可用余额部分结算（现金永不为负），账本只记实际移动金额，"投影 == 账本净额"守恒不变式与回滚测试落地（`LedgerEntryRepository.net_for_account`）；余额不足从死代码警告变为 `food_insecurity_warning` 效果日志实际触发
- 世界舞台新增可切换的"像素质感"渲染：低分辨率渲染目标 + 最近邻放大（A Short Hike 式真像素化）+ Bayer 4×4 有序抖动色阶量化 + 暗角，默认开启，舞台右下角可一键对比
- 可读取现有 run 或推进 tick 的运行质量评估 CLI，输出动作、导演、主体告警、记忆与性能指标
- 数据库 readiness 探针 `/api/ready`，供部署切流前检查关键依赖
- Voxel plot / parcel 布局模型、入口、角色锚点和标准场景无重叠测试
- PostgreSQL integration tests 进入 GitHub Actions
- `TickPersistenceCoordinator`：tick 核心写入（agent location、run tick、event writer）收敛到同一写入事务，失败整体回滚，不留半写入数据
- day boundary 写入事务语义锁定：morning planning 失败不半更新 `agent.current_plan`；evening reflection 与 memory promotion 合并到同一事务
- scenario updater 拆分 `apply_*()` no-commit 入口与 `persist_*()` 独立提交入口；bundle / open world seed 补失败回滚测试，锁定不留下半初始化数据
- 事务友好的 repository `add*` / `set*` / `*_no_commit` 方法，支持上层事务组合
- 测试造数收敛：`make_run_with_location_agents` 等 factory 与 isolated service / scheduler / orchestrator / bundle fixture 辅助进入 `backend/tests/`
- `LlmCallWriter` 契约测试：telemetry 持久化失败不抛出异常，保持 best-effort 语义
- Jev 决策后端与分层认知设计文档（`docs/product/FEATURE_JEV_COGNITION.md`，roadmap Phase 7 立项；后暂缓并记录重启条件）
- 心智模型情感层落地设计文档（`docs/product/FEATURE_MENTAL_STATE.md`，roadmap Phase 8 立项：结构化 `mental_state.emotions`、tick 事务内事件驱动更新、决策上下文注入）
- 心智状态情感层 M1：`Agent.status.mental_state.emotions`（4 基础情绪 + 唤醒度，valence 派生不存储）——tick 事务内事件驱动更新（先衰减后增量）、治理反馈/动作被拒/导演事件增量规则、`capabilities.mental_state` 门控（默认开启）、seed 基线初始化与 `initial.yml` 覆盖
- 心智状态情感层 M2：决策上下文注入——reactor / planner / reflector 上下文与决策 prompt 新增 `self_mental_state` 派生摘要（mood 标签对齐 reflector 词汇表），system.md 认知规则补充内部状态条款；日界反思 mood 对快层情绪对账回写（随反思事务提交）。纯函数收敛到 `app/sim/mental_state`
- 心智状态情感层 M3：可见与评估——新增 `GET /runs/{run_id}/agents/mental-states` 批量端点、`AgentMemoryResponse.emotional_valence` 透出、run_quality `mental_state` 指标（valence 起止均值、主导情绪分布、变化密度）；前端 agent 信号面板新增心智状态卡与记忆情绪徽标
- Godot 具身客户端线收敛决策：冻结为 labs 隔离实验，像素 voxel 舞台确认为主观察面（GODOT 两篇文档状态更新）
- `CURRENT_ARCHITECTURE.md` 基线刷新至 2026-09-27：cognition 包拆分后的模块结构、tick 事务链纳入 mental_state、情感层与 run quality 能力清单、设计张力更新
- 心智状态情感层基线对照实验报告（`docs/operations/MENTAL_STATE_BASELINE_RUN.md`）：三轮实验，情绪系统经调参后健康（目标逼近式动力学 + 离线回放校准，顶格率 31.2%→0%）；行为分布层效应在 run-to-run 方差内未证实；暴露并修复 isolated tick 状态静默回滚、情绪分类 allow 优先级失效、talk_rejected 短 id 外键违规三个存量 bug
- 心智状态情感层离线回放校准器（`backend/scripts/mental_state_replay.py`）：用真实 run 事件流回放情绪动力学并计算验收指标（信息区间/顶格率/mood 多样性/显著事件峰值），支持参数网格搜索，零 LLM 成本
- run_quality 新增 `emotion_action` 逐居民情绪-动作关联指标：决策前情绪（确定性回放）× 当 tick 实际动作的联结统计（各动作 valence/arousal 均值、mood 动作率、相关系数），mental_state 未开启自动跳过；先导分析确认"情绪→行为"信号存在（arousal→rest 负相关跨 run 一致）
- 本地 Jev 决策端点选型与实测（laya，`/v1/systemone` 兼容）：部署 runbook `docs/operations/JEV_LOCAL_DEPLOYMENT.md` 与基准复现脚本 `scripts/jev-local/`

### Changed
- 合并前后端依赖和 CI 更新。前端同步升级 React Three Fiber 以支持 React 19.3，Three.js 与类型包对齐至 0.185 系列。后端与前端分别使用 uv 和 pnpm 冻结安装。
- **不兼容变更**　缺少冻结快照的旧世界需要恢复原快照或重建。将本地 `TRUMANWORLD_ANTHROPIC_*` 配置按 [.env.example](.env.example) 迁至 `TRUMANWORLD_LLM_*`，不要提交密钥。旧记忆工具统一为 `recall`。
- 默认使用 LangGraph，Claude Agent SDK 改为可选依赖。开发环境 PostgreSQL 版本声明对齐 18.7。
- 合并 run 列表计数查询，减少前端重复加载。世界快照和 pulse 合并并发请求，pulse 并行读取。日计划调度可配置。
- 导演控制台优化地图、抽屉、事件卡片、筛选、长列表和无障碍交互，降低体素舞台渲染分辨率。
- 仓库开发说明统一到 `AGENTS.md`，明确使用 uv 和 pnpm。
- 世界舞台居民从程序化体素小人改为程序化像素精灵（16×22 手工像素稿 + 按居民稳定配色，idle/walk 帧动画 + 2Hz 离散呼吸 + 贴地阴影），正面视角与正南相机匹配
- 世界舞台布局改为街区网格：地块吸附 4 单位粗网格、矩形地块/台地取代圆形草盘、道路统一走曼哈顿 A* 横平竖直（authored 导航只决定地块期望位置，不再直接决定道路形态）
- 世界舞台相机从 45° 等距改为正南 3/4 俯视：世界横轴在屏幕上保持水平，呈现经典俯视角 RPG 的"横平竖直"读感
- 世界舞台光照改为定向光主导：压低半球环境光、降低太阳高度角拉长投影，补偿正南视角下建筑的立体感
- 世界舞台新增无限草地衬底，平移镜头时不再出现世界边界外的虚空留白；平移范围被限制在世界整体边界的 1.75 倍以内，拖到边界即停
- 世界舞台补充程序化像素纹理：屋面 cone 获得瓦片横纹（错缝双色带）、草地衬底获得稀疏噪点颗粒，均为确定性散列生成的乘法贴图
- 世界舞台新增落地感与氛围效果：建筑/行道树径向接触阴影、海面波光漂纹（3Hz 离散步进）、傍晚/夜晚路灯暖晕；对话气泡、活动标签与舞台按钮改为硬边框像素风容器
- `SimulationService.run_tick` 回归 orchestration 角色，写入细节下沉到 `TickPersistenceCoordinator` 与 memory / relationship / governance / economic persistence 专门模块，原 `sim/persistence.py` 职责过密问题完成拆分
- 大型测试文件按行为主题拆分：`test_scenarios.py`（约 1285 → 950 行）、`test_service_runtime.py`（约 1368 → 756 行）、`test_service_isolated.py`（约 1155 → 322 行），并拆出 open world / relationship / conversation / prepare_intents 等主题文件
- 前端长组件拆分：`town-map.tsx` 拆出小地图、viewport hook 与工具模块；Phaser `world-scene` 拆出 style、geometry、sync、interactions、textures、stage 等 helper
- store 层测试改为 async fixture 风格，后端全量测试不再出现 coroutine `RuntimeWarning` summary
- 前端补充页面级用户流测试：首页运行列表、世界页快照与视图切换、Timeline 事件回放，以及后端不可达错误态；app 级测试 helper 抽出复用
- 工程 roadmap 重构为只保留进行中与规划中的工作，已完成阶段整理进本 CHANGELOG
- Director 单次预算提高到 `$0.20`，并禁用不需要的 Claude SDK 工具上下文以降低调用成本
- 非开发环境必须设置 `TRUMANWORLD_DEMO_ADMIN_PASSWORD`
- Railway 使用仓库根目录构建、pre-deploy 迁移和数据库 readiness healthcheck
- 世界页改进窄屏滚动与侧栏覆盖行为

### Removed
- 移除世界舞台的距离雾，避免清晨等时段画面大面积发白影响观察
- 移除世界舞台四条不与街道对齐的装饰性道路出口（网格化后它们会浮空或扎进海里）
- 移除未完成的自由动作 consequence / state delta 链：运行时动作收敛为 `move` / `talk` / `work` / `rest`，后续业务动作以确定性用例重新设计

### Fixed
- 修复居民从室内出门时被新快照打断后困在邻楼避障区的问题，保留街道障碍并经最近可达边缘衔接门廊。导演停业、停电遇到明确的模拟步冲突时有限重试。本地世界读取独立设置超时并记录慢请求和断连耗时。
- 修复 Win64 居民冷启动时可能在 `FMorphVertexBufferPool::GetReadingIndex` 触发的断言。采用 UE 5.9 计算蒙皮缓存专用着色器，快照与 Live 绑定角色时校验每档 LOD 并记录 `TW_SKIN_PATH`。升级需重新烘焙，旧资源包与新程序不能混用。
- 暂停和调整模拟倍速后立即使世界读取缓存失效，避免暂停时客户端继续显示旧倍速直到缓存过期。
- FastAPI 升级后，HTTP 日志和指标保留完整路由模板（如 `/api/runs/{run_id}`）。导演审核收到无效决策时，回退日志保留提案与耗时。
- 修复 UE 5.9 无渲染器导入时海面材质编译失败，以及路边花带在打包后回退到默认材质的风险。导入器会识别旧花带缓存并单独升级。自动化日志不再把命令行的零警告汇总计为警告。
- UE Live 日志现在按请求和居民关联寻路、StateTree 与道具交互。阻塞记录包含失败路段、起终点和可识别的障碍边界。打包版补齐启动失败与退出摘要，单独保留引擎断言和调用栈，便于区分进程退出、路线恢复和仍在等待的居民。
- 修复 Windows 后端启动和 Git Bash 改写前端 API 地址的问题，手动推进 tick 后正确显示暂停状态。
- 修复 LLM 指标未汇总带标签的 Prometheus 序列的问题，更新 DeepSeek V4.1 Flash 的分时计价。
- 修正首批咖啡杯减面后绿带拉伸的问题。专用 UV 修正仅匹配该原始 GLB 的哈希。
- 修复经济扣款的两个存量缺陷：`add_cash` 的 `max(0.0, ...)` 钳制会让余额不足时的差额静默消失（现改为 settled 部分结算，账本只记实际移动金额）；`process_tick_consumption` 的 `food_insecurity_warning` 因钳制后现金永不小于 0 而成为不可达死代码（现按 `settled < total_cents` 触发）
- 删除 run 时同步清理账本条目（`ledger_entries`）
- 运行质量评估禁止与自动调度并发推进 tick，并将 agent 记忆快照合并为单次批量查询
- 删除 run 时同步清理治理案件、限制和经济状态/日志
- 世界 pulse 首次轮询、时间线筛选分页与迟到响应竞态
- Demo 权限状态请求失败时改为只读 fail-closed
- Docker 开发链路统一使用 `uv --group dev` 和 pnpm
- Git hooks 安装入口、CI path filters 与 Railway config-as-code 漂移

---

## [v0.1.0] - 2026-03-07

### Added
- GitHub Actions CI 工作流 (Python lint + pytest)
- GitHub Actions 前端 CI 检查 (lint + build)
- pytest 覆盖率报告集成 Codecov
- OpenAPI 文档增强 (tags, summaries, descriptions, examples)
- README.md 添加 CI 和 Codecov 徽章
- GitHub 仓库配置 topics 和 description
- 初始项目骨架
- MVP 产品与技术文档
- `agents/` 配置驱动的 Agent 注册表
- FastAPI 后端基础架构
- Next.js 导演控制台骨架
- SQLAlchemy 数据模型
- Alembic 迁移配置
- Makefile 开发命令
- MIT License 文件
- 开发文档：DEVELOPMENT.md, INDEX.md, CONTRIBUTING.md

### Changed
- README 重构为产品宣传风格
