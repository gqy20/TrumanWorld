# Changelog

## [Unreleased]

- 小镇玩家与居民共用铺装和障碍范围，禁止抄近路穿过草坪、灯座和花圃。玩家受阻时沿边移动，居民按可通行空间转身、排队和让行。

- UE 试玩默认离屏运行，按原尺寸 PNG 操作，保留 `VISIBLE=1` 发行包验收。试玩默认 1080p 高画质，展示默认 1440p Epic，支持 30/60 FPS。下次打包后，首次启动在屏幕和内存允许时选用 1080p 高画质，保留已有设置。

- [AI 玩家试玩](docs/product/FEATURE_AI_PLAYTEST.md) 支持 Win64 正式客户端独立开局、逐步操作、原速录像、中文解说字幕和三人串行验收。报告分别列出玩家自报、日志证据、卡点截图和跨版本统计。

- 试玩版 `0.1.0-alpha.2` 并行打开主菜单和本地服务，分阶段提示加载进度。交谈显示等待时间、离开和失败原因，回复按对象匹配。改善跟拍、多人取景和室内遮挡。

- [Windows 试玩版](docs/operations/UE_OFFLINE_GAME.md) 采用独立 Shipping 构建，新增统一入口、快速体验、引导、显示偏好和上次身份恢复。存档管理支持重命名、复制、备份和恢复。

- [可玩小镇 P3](docs/operations/TOWN_DEMO.md#与居民交谈) 可点选近邻、查看私人对话、多人交谈、分享线索、确认邀约和交易。咖啡馆支持领取、冲泡、入座与饮用。导演可在同一存档调整天气、补充样品和回看公开事件。新增 Win64 长时运行与帧时间统计。

- [可玩小镇 P2](docs/product/FEATURE_PLAYABLE_TOWN.md) 支持接管居民、位置同步、进出室内、中文交谈、个人笔记追问与分享、查看需求及购买咖啡。新增 [Win64 离线客户端](docs/operations/UE_OFFLINE_GAME.md)，包含本地后端、画质选项与存档恢复检查。

- 开发命令统一到 `make help`，新增本机临时数据库验收、UE 增量编译、游戏启动和 HUD 录像拼接检查。CI 共用测试入口。Web 单机包改用 `make package-windows`，移除独立 PowerShell 打包脚本。
- Windows 开发服务按工作树管理，端口占用不再自动结束进程。移除 `frontend-clean-port`、`db-migrate`、`clean-logs` 和 `clean-logs-all`，分别用 `check-ports`、`migrate` 和 `logs-prune`。日志清理默认预览，删除需显式指定 `APPLY=1`。

- 小镇内可切换导演、楚门和观察者。楚门支持步行、调查异常与询问同地居民，线索随存档保留。
- UE 平滑居民步态与跟拍镜头，开发版可录制含 HUD 的游戏画面。

- UE 归档回放按实际采集帧号推进，导出后校验 30 FPS 成片。修复 Windows 多工作树 Zen 缓存路径覆盖问题。

- UE 开发版新增[本地多身份入口](docs/operations/TOWN_DEMO.md#本地多身份游戏)，支持新建世界、自动保存、继续游戏和观察者、楚门、导演三种身份。INT-017 增加独占控制与超时释放，默认关闭，PostgreSQL 需迁移至 `20261227_000001`。

- 普通居民新增 24 份独立参考图和绑定模型的 Blender 动作配置，UE 支持按编号增量导入及缺失时恢复共享外观。

- 新建小镇可选 6、12、30 名常住居民。普通居民按日程上班、消费、交谈、投票。见[人口设置](docs/operations/TOWN_DEMO.md#常住人口)。

- 小镇支持居民选址、投诉复议和移位。UE 显示单件搬运，导演可查看候选地、经营与客流。新增 Live 和归档回放录屏。
- 新运行按在岗时段结算配餐。模型仅就限定议题提供建议，可离线复用。详见[五日对照](docs/engineering/INTEGRATION_TESTING.md#五日经营与选址)。

### 升级前检查

- **存档与数据库**　先备份，再执行 Alembic 迁移至 `20261226_000002`。缺少冻结快照的旧世界需要恢复原归档或重建。账本和资产市场包含表结构迁移，市场迁移已在 PostgreSQL 17 双向验证。
- **配置**　按 [.env.example](.env.example) 将 `TRUMANWORLD_ANTHROPIC_*` 迁至 `TRUMANWORLD_LLM_*`。非开发环境必须设置 `TRUMANWORLD_DEMO_ADMIN_PASSWORD`。默认使用 LangGraph，Claude Agent SDK 为可选依赖，旧记忆工具统一为 `recall`。
- **Win64**　修复 `FMorphVertexBufferPool::GetReadingIndex` 冷启动断言后需重新烘焙。UE 5.9 使用计算蒙皮缓存，按 `TW_SKIN_PATH` 核对各档 LOD。新程序不能混用旧资源包。

### Added

- **空间改造**　新建小镇支持咖啡馆外摆、住户庭院与广场合资休息区。UE 和 Web 可检查表决、资金和使用记录。新增 [T4 运行校验和演示](docs/operations/TOWN_DEMO.md#小镇社会)，需重新打包 UE。无新增数据库迁移。

#### 居民、仿真与规则

- [智能体 A–D](docs/engineering/AGENT_WORLD_ARCHITECTURE.md) 按运行冻结场景与种子，隔离个人记忆，记录技能授权、信念修订、决策过程和跨日承诺。
- E1–E6 加入自主邀请、见闻转述、技能传授和次日赴约。F1–F7.6 增加检查点分支、意图回放、目标重排、受阻改约和参数审核。默认策略 K 启用多对象选择、关系维护与自主拜访。精细重复衰减和全部转述统一评分保留为实验。[七日与三十日结果](docs/engineering/AGENT_WORLD_ARCHITECTURE.md#1016-f7--自主社交和策略筛选)。
- [情绪](docs/product/FEATURE_MENTAL_STATE.md)与[需求](docs/product/FEATURE_NEEDS.md)随 tick 更新并进入决策摘要。新增 `agents/mental-states` 批量查询和记忆情绪值。关闭需求能力时保留已有数据。
- [账本与市场](docs/product/FEATURE_ECONOMY.md)使用整数分结算，`cash` 保留浮点投影。支持挂牌、撤单、购买和 `GET /runs/{run_id}/market`。同一步抢购按顺序裁决，转账、所有权、住房锚点和成交记录一起回滚。
- 动态规则 M1–M3 支持 `propose_rule`、去重、审核、激活、过期与撤销。仅在显式启用且有审核器时自动审核短期低风险提案，模型异常不再默认批准。
- [小镇社会](docs/product/FEATURE_TOWN_SOCIETY.md)在新建六人小镇中加入咖啡馆与办公室独立结算、居民营业时间表决、雇佣、借款、合作出资及互助组。UE 和 Web 导演台共享 INT-016 快照。旧运行不补造账户，无数据库结构迁移。

#### 导演与三维小镇

- 时间线可追踪公开关联事件，重连后按事件 ID 补读去重。人物卡区分计划、候位、入座和执行。自动镜头支持多人对话取景和动态遮挡检查。
- 居民增加转弯减速、排队跟随、视线变化与咖啡馆双人递杯。F9 切换晴、阴、雨，F8 控制海浪、雨声、脚步与放杯音效。

- UE 导演台和 Web 三维舞台增加居民头顶状态、动作进度、公开对白与事件反馈。远景精简标签，近景对白渐入渐出，点击可查看同一会话。

- [Windows 演示](docs/operations/TOWN_DEMO.md)支持 23 幕离线剧情（默认 10 分钟）、自由镜头和 Live。`tools/unreal/LiveDemo.cmd` 启动隔离的临时世界。[便携包](docs/operations/TOWN_DEMO.md#win64-便携包和冷启动验证)提供图形启动器、用户安装、版本与 SHA-256 校验。
- [中文导演界面](docs/operations/TOWN_DEMO.md#中文导演视角)支持八种镜头、自动跟拍、静态遮挡检查和人物地点互跳。窗口适配 DPI 和超宽屏。可暂停、单步、以 0.25–8 倍速运行，回看最近 128 条公开事件。
- Web 和 UE 支持[关店与停电](docs/operations/DEMO_INTERVENTIONS.md)。[工作台](docs/operations/TOWN_DEMO.md#时间剧情与干预)可查最近 32 条记录并撤销生效中的限制。已有运行默认只读。干预按运行及请求 ID 去重，等价重试不延长期限。
- 六名居民通过 StateTree 驱动[寻路和动作过渡](docs/engineering/UNREAL_AUTOMATION.md#居民寻路与动作过渡)。六处室内使用 Smart Objects 预约、候位、使用和释放工位。切镜保留动作和占用，中断时归还道具。
- [七处建筑](docs/references/streetscape/README.md)接入 PBR 和三档 LOD。街区增加后街、庭院、步道、植被、海岸和动态水面。住宅、公寓、咖啡馆、办公室、医院和商场可切换室内剖面。
- [模型生产](art/tripo/narrative_world/demo/README.md)支持 Tripo 预算预演、候选缓存、GLB 校验和分批续传。`--alice-sample` 预览 [Alice](docs/references/characters/alice/README.md)，`--studio-cast` 预览[全体居民](docs/references/characters/README.md)，`--lod-run` 启用[咖啡馆道具](docs/engineering/UNREAL_AUTOMATION.md#咖啡馆街区接入)。

#### 工程与观测

- [UE 自动化](docs/engineering/UNREAL_AUTOMATION.md)按运行归档 `events.jsonl`、截图、回放终态、心跳与崩溃栈。`make contracts-check` 核对[跨端契约](contracts/README.md)，`DeviceCheck.cmd` 验证实际显卡。新增[长测与居民行为检查](docs/operations/TOWN_DEMO.md#demo-整体验收)及[缓存清理和录制归档](docs/operations/TOWN_DEMO.md#查看和清理缓存)。
- [运行质量 CLI](docs/operations/RUN_QUALITY.md)统计动作、导演、告警、记忆、情绪和性能。`mental_state_replay.py` 可离线校准情绪，`emotion_action` 关联决策前状态与实际动作。
- PyInstaller 独立包支持 SQLite 初始化和 FastAPI 托管静态前端。新增 PostgreSQL COPY 迁移脚本、`/api/ready` 探针和 CI 集成测试。Railway 在发布前执行迁移。

### Changed

- 手动与调度推进共享 tick 写入事务。位置、步数、事件和场景更新失败时整体回滚。晨间计划与晚间反思各自原子写入，遥测失败仅告警。[事务边界](docs/engineering/CURRENT_ARCHITECTURE.md)。
- Web 合并并发快照与 pulse 读取，优化长列表、窄屏抽屉与键盘操作。舞台采用地块网格、像素精灵、正南 3/4 视角、可切换像素渲染和动态光影。Godot 自 2026-09-27 起冻结在 labs。
- React Three Fiber 适配 React 19.3，Three.js 与类型包对齐 0.185。开发数据库版本声明为 PostgreSQL 18.7。前后端使用 pnpm、uv 冻结安装。导演单次预算调整为 `$0.20`。
- 拆分持久化模块、前端地图组件与大型测试，补充页面级用户流和异步 fixture。项目约定统一到 [AGENTS.md](AGENTS.md)。

### Removed

- 移除 Web 舞台距离雾和四条悬空装饰道路。移除未完成的自由动作 consequence / state delta 链，业务动作由确定性规则裁决。

### Fixed

- 修复居民出门时被新快照打断后困在邻楼边界的问题。停业和停电仅在明确收到 `RUN_TICK_IN_PROGRESS` 时有限重试。本地快照读取独立计时，暂停和倍速变更立即刷新缓存。
- 修复海面材质无渲染器导入、路边花带和咖啡杯 UV 问题。杯身修正限定原 GLB 哈希。旧花带缓存可单独升级。路径阻塞日志增加路段、起终点和障碍边界。自动化日志不再把零警告汇总计为警告。
- 余额不足时按实付金额记账，`settled < total_cents` 触发食物不足告警。删除运行时同步清理账本、治理与经济状态。运行质量评估与自动调度互斥。
- 修复首次轮询、时间线分页和迟到响应竞态。权限查询失败时界面只读。修复 Windows 启动、Git Bash 地址改写、Docker 开发依赖、Git hooks 和 CI 路径过滤。
- HTTP 日志保留路由模板，审核回退记录提案与耗时。修复带标签的 Prometheus 指标汇总，更新 DeepSeek V4.1 Flash 分时计价。

### 实验与历史基线

| 条件 | 结果与限制 |
|---|---|
| [UE M0–M2.1](docs/engineering/UNREAL_AI_NATIVE_WORKFLOW.md) | 5 个 Web GLB、6 名角色、108 段动画。首帧 7 地点、15 路段。30 Hz 回放两次比对终态，1.5、9、13.5 秒取样，偏差超过 1 cm 判错 |
| [咖啡机四组对照](docs/engineering/UNREAL_AUTOMATION.md#本地批量复验) | H3.5 五件道具共 300 Studio 积分，P2.0 另三组共 145 积分，含两次试用 |
| [道具减面](docs/engineering/UNREAL_AUTOMATION.md#道具减面与-lod) | 每件取一份，关闭 Nanite。合计 122,998 三角面，LOD0/1/2 分别为 30,498、15,248、7,622。Alice 近景另从 99,002 降至 44,000 |
| [咖啡馆三组对照](docs/engineering/UNREAL_AUTOMATION.md#咖啡馆性能对照) | 实例化减少绘制调用，降低贴图等级未见额外显存收益。[6、48、120 人负载](docs/operations/TOWN_DEMO.md#p2-多档负载与联调)与[真实后端联调](docs/engineering/INTEGRATION_TESTING.md)分别记录 |
| [三轮情绪对照](docs/operations/MENTAL_STATE_BASELINE_RUN.md) | 顶格率从 31.2% 降至 0%，未证实行为分布效应。修复隔离 tick 回滚、allow 分类优先级和 talk_rejected 短 ID 外键问题 |
| [Jev 本地测试](docs/operations/JEV_LOCAL_DEPLOYMENT.md) | laya 的 `/v1/systemone` 端点已实测，决策后端接入暂缓 |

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
