# 更新记录

## [Unreleased]

- 延时班店员可持续值守，空闲居民可接上刚听到的昨日话题。混合实验支持续谈、邀约、转述工作线索及独立的营业复议表决。五日[审计](docs/engineering/UNREAL_AUTOMATION.md#从同场到第三句)补充关键词轮次和每条行动回执成本，修复复议否决次数覆盖费用预留的问题。

- 五日独立离线实验新增自然重逢、续谈、中断及晚间经营统计。咖啡馆获准延时后，次日起调整普通店员的班次。柜台无人值班或没有可售库存的时段不计入[营业复议](docs/product/FEATURE_TOWN_SOCIETY.md#咖啡馆营业时间复议)。

- 普通居民可找熟人续谈昨日话题并接第三句。新镇店员可依据两晚成交记录提议缩短晚班，表决历史随存档保留。`make town-benchmark-view` 展示[谈话、信任和营业复议对照](docs/engineering/INTEGRATION_TESTING.md#续谈与营业复议-int-026)。

- 新增 [离线社会行为基准](docs/engineering/UNREAL_AUTOMATION.md#离线社会行为基准)。`make town-benchmark` 复现隔夜赴约与停电改约，核对信息来源。五日对照增加同场、开口、回复、第三句的分段统计。

- 测试固定计费时段、暂停计时、缓存过期和随机序列。常规 CI 隔离真实 SDK 与付费实验，单元测试拦截未模拟的外部请求。

- [实验管理](docs/engineering/UNREAL_AUTOMATION.md#批量实验)支持 Make 批量调度、停止派发、续跑、查询预算和独立审计。阶段报告隔离持锁场次。修复计划休息次数覆盖即时休息回执的问题。

- 同楼住户按房间区分可见范围、交谈和物品占用，UE 室内视图同步分户。居民能选择可达的外出地点，重逢时能接续公开话题。

- [多种子对照](docs/experiments/AGENT_TRIALS.md#跨日对照方案)共用预算，支持隐藏隔夜偏好提示。按请求核账，单列断网回退、汇总缺失和中断样本。

- 修复 UE 步行位置被覆盖、松键后反复上报和短按丢失的问题。离屏导览会等往返位置同步完成再切换角色。

- [居民 AI 实验](docs/engineering/UNREAL_AUTOMATION.md#居民-ai-实验)按世界时间停止，可指定种子和预算上限。按日核对双向交谈和经营账目，追踪晚间偏好与次日行动。模型改选动作时，自动核对下一帧的公开记录。

- 源码版可在隔离存档中用真实模型试玩。核心居民能把昨晚的偏好带入日程，普通居民可以接话和结束交谈。行动决策只向已到店的居民提供咖啡馆库存。默认离线，Windows 发行包不变。

- 过期或已处理的偶遇不再反复打断居民。忽略路人时保留原定工作、移动、活动、休息和交谈。修复晚间寒暄耽误回家、睡前发言在次晨出现的问题。在家换个邻居搭话也会沿用 20 分钟的寒暄间隔，接话和邀约照常进行。

### Windows 试玩与人物交互 · 0.1.0-alpha.3 本地构建

- 显示设置支持 2560 × 1440。Shipping 可用 `Runtime/DeviceCheck.cmd` 核验实际显卡、分辨率和帧耗时。
- 居民转身接近目标时减速，空手说话时手指随语气收放，抬杯与放杯使用完整过渡。跟拍避开薄屋顶，多人镜头优先让脸部错开。
- 加载网格时预热图形管线，限制并行预编译线程，提前加载办公室杯子。Windows 离屏进程请求保留引擎计时精度。
- 恢复草稿时显示重发提示。导演引导在确认目标地点停电后推进，恢复供电后更新提示。主动提问收到回复后才推进引导。可用 `make ue-test-guide` 和 `make ue-test-retry` 离屏复测。
- 实时试玩异步预载办公室家具，跳过编辑器内嵌 Python。位置文件被 UE 替换时等下一次同步。性能报告按阶段拆分长帧，`make ue-benchmark INSIGHTS=1` 可采集性能追踪。
- 开发版在交谈失败后保留当前身份最近一条草稿，靠近原居民按 T 查看，回车才会重发。历史消息标明步数。离线居民能回答饮品偏好。
- 快速停电和停业记录地点与请求 ID，切回导演后可继续核对。开始按钮首次确认后锁定，避免重复开局。
- 门口预留通行空间，跟拍检查头部遮挡，放缓站立和坐姿转身。换视角时保留角色资源，恢复已有的室内站位。排队时优先保留原地，减少相互换位。
- Windows 录制增大管道缓冲区。新增 `make ue-benchmark`，可关闭录制复测同一玩法路线。验收区分游戏帧率、采集帧率、模拟时间和真实等待时间。

- [试玩版 0.1.0-alpha.2](docs/PLAY.md) 从 TrumanWorld.exe 启动，主菜单与本机服务并行加载。可跳过引导、保存显示偏好、继续上次身份、重命名和备份存档。
- 可在同一存档切换观察者、楚门、居民和导演。调查、笔记、余额与交谈按身份保存。接管后可步行、进店、分享线索、约见、借款、合作和购买咖啡。交谈显示等待和失败状态，回复按对象匹配。
- 咖啡馆可领取样品、冲泡、入座和饮用。导演可暂停、调速、改变天气、补给和追查事件。
- 开发版玩家和居民共用铺装与障碍数据，受阻时沿边移动或绕行。切换身份时对齐角色位置，步行验收要求每次同步成功。

### 升级前检查

- **存档与数据库**　备份后执行 `make migrate`，当前迁移链包含成长记录 `20261226_000002` 和独占控制会话 `20261227_000001`。INT-017 独占控制默认关闭，租约超时后释放。冻结快照缺失时需恢复原归档或重建。账本和市场迁移已在 PostgreSQL 17 双向验证。
- **配置**　按 [.env.example](.env.example) 将 `TRUMANWORLD_ANTHROPIC_*` 迁至 `TRUMANWORLD_LLM_*`。非开发环境必须设置 `TRUMANWORLD_DEMO_ADMIN_PASSWORD`。默认使用 LangGraph，Claude Agent SDK 为可选依赖，旧记忆工具统一为 `recall`。
- **Win64**　修复 `FMorphVertexBufferPool::GetReadingIndex` 冷启动断言后需重新烘焙。UE 5.9 使用计算蒙皮缓存，按 `TW_SKIN_PATH` 核对各档 LOD。新程序不能混用旧资源包。

### 居民、仿真与规则

- [人口设置](docs/operations/TOWN_DEMO.md#常住人口)支持 6、12、30 人。24 名普通居民按日程行动，拥有独立模型和动作配置，可按编号增量导入，资源缺失时恢复共享外观。
- [智能体 A–D](docs/engineering/AGENT_WORLD_ARCHITECTURE.md) 按运行冻结场景与种子，隔离个人记忆，记录技能授权、信念修订、决策过程和跨日承诺。
- E1–E6 加入自主邀请、见闻转述、技能传授和次日赴约。F1–F7.6 增加检查点分支、意图回放、目标重排、受阻改约和参数审核。默认策略 K 启用多对象选择、关系维护与自主拜访。精细重复衰减和全部转述统一评分保留为实验。[七日与三十日结果](docs/experiments/AGENT_TRIALS.md#1016-f7--自主社交和策略筛选)。
- [情绪](docs/product/FEATURE_MENTAL_STATE.md)与[需求](docs/product/FEATURE_NEEDS.md)随 tick 更新并进入决策摘要。新增 `agents/mental-states` 批量查询和记忆情绪值。关闭需求能力时保留已有数据。
- [账本与市场](docs/product/FEATURE_ECONOMY.md)使用整数分结算，`cash` 保留浮点投影。支持挂牌、撤单、购买和 `GET /runs/{run_id}/market`。同一步抢购按顺序裁决，转账、所有权、住房锚点和成交记录一起回滚。
- 动态规则 M1–M3 支持 `propose_rule`、去重、审核、激活、过期与撤销。仅在显式启用且有审核器时自动审核短期低风险提案，模型异常不再默认批准。
- [小镇社会](docs/product/FEATURE_TOWN_SOCIETY.md)在新建六人小镇中加入咖啡馆与办公室独立结算、居民营业时间表决、雇佣、借款、合作出资及互助组。UE 和 Web 导演台共享 INT-016 快照。旧运行不补造账户，无数据库结构迁移。
- **空间改造**　新建小镇支持咖啡馆外摆、住户庭院与广场合资休息区。UE 和 Web 可检查表决、资金和使用记录。新增 [T4 运行校验和演示](docs/operations/TOWN_DEMO.md#小镇社会)，需重新打包 UE。无新增数据库迁移。
- 小镇支持居民选址、投诉复议和移位。UE 显示单件搬运，导演可查看候选地、经营与客流。新增 Live 和归档回放录屏。
- 新运行按在岗时段结算配餐。模型仅就限定议题提供建议，可离线复用。详见[五日对照](docs/engineering/INTEGRATION_TESTING.md#五日经营与选址)。

### 导演与三维小镇

- 时间线可追踪公开关联事件，重连后按事件 ID 补读去重。人物卡区分计划、候位、入座和执行。自动镜头支持多人对话取景和动态遮挡检查。
- 居民增加转弯减速、排队跟随、视线变化与咖啡馆双人递杯。F9 切换晴、阴、雨，F8 控制海浪、雨声、脚步与放杯音效。
- UE 导演台和 Web 三维舞台增加居民头顶状态、动作进度、公开对白与事件反馈。远景精简标签，近景对白渐入渐出，点击可查看同一会话。
- [Windows 演示](docs/operations/TOWN_DEMO.md)支持 23 幕离线剧情（默认 10 分钟）、自由镜头和 Live。`tools/unreal/LiveDemo.cmd` 启动隔离的临时世界。[便携包](docs/operations/TOWN_DEMO.md#win64-便携包和冷启动验证)提供图形启动器、用户安装、版本与 SHA-256 校验。
- [中文导演界面](docs/operations/TOWN_DEMO.md#中文导演视角)支持八种镜头、自动跟拍、静态遮挡检查和人物地点互跳。窗口适配 DPI 和超宽屏。可暂停、单步、以 0.25–8 倍速运行，回看最近 128 条公开事件。
- Web 和 UE 支持[关店与停电](docs/operations/DEMO_INTERVENTIONS.md)。[工作台](docs/operations/TOWN_DEMO.md#时间剧情与干预)可查最近 32 条记录并撤销生效中的限制。已有运行默认只读。干预按运行及请求 ID 去重，等价重试不延长期限。
- 六名居民通过 StateTree 驱动[寻路和动作过渡](docs/engineering/UNREAL_AUTOMATION.md#居民寻路与动作过渡)。六处室内使用 Smart Objects 预约、候位、使用和释放工位。切镜保留动作和占用，中断时归还道具。
- [七处建筑](docs/references/streetscape/README.md)接入 PBR 和三档 LOD。街区增加后街、庭院、步道、植被、海岸和动态水面。住宅、公寓、咖啡馆、办公室、医院和商场可切换室内剖面。
- [模型生产](art/tripo/narrative_world/demo/README.md)支持 Tripo 预算预演、候选缓存、GLB 校验和分批续传。`--alice-sample` 预览 [Alice](docs/references/characters/alice/README.md)，`--studio-cast` 预览[全体居民](docs/references/characters/README.md)，`--lod-run` 启用[咖啡馆道具](docs/engineering/UNREAL_AUTOMATION.md#咖啡馆街区接入)。

### 工程与观测

- [AI 试玩](docs/product/FEATURE_AI_PLAYTEST.md) 默认离屏，支持按原尺寸 PNG 操作、中文解说和三人串行验收。显式设置 `VISIBLE=1` 可验证 Shipping 客户端。报告分列玩家自报、日志证据与卡点截图。
- 试玩默认 1080p 高画质，展示默认 1440p Epic，支持 30/60 FPS。新包首次启动将在设备允许时选用 1080p 高画质，已有配置保留。Win64 增加长时运行与帧时间统计。
- 开发命令统一到 `make help`，新增本机临时数据库验收、UE 增量编译、游戏启动和 HUD 录像拼接检查。CI 共用测试入口。Web 单机包改用 `make package-windows`，移除独立 PowerShell 打包脚本。
- Windows 开发服务按工作树管理，端口占用不再自动结束进程。移除 `frontend-clean-port`、`db-migrate`、`clean-logs` 和 `clean-logs-all`，分别用 `check-ports`、`migrate` 和 `logs-prune`。日志清理默认预览，删除需显式指定 `APPLY=1`。
- UE 归档回放按实际采集帧号推进，导出后校验 30 FPS 成片。修复 Windows 多工作树 Zen 缓存路径覆盖问题。
- [UE 自动化](docs/engineering/UNREAL_AUTOMATION.md)按运行归档 `events.jsonl`、截图、回放终态、心跳与崩溃栈。`make contracts-check` 核对[跨端契约](contracts/README.md)，`DeviceCheck.cmd` 验证实际显卡。新增[长测与居民行为检查](docs/operations/TOWN_DEMO.md#demo-整体验收)及[缓存清理和录制归档](docs/operations/TOWN_DEMO.md#查看和清理缓存)。
- [运行质量 CLI](docs/operations/RUN_QUALITY.md)统计动作、导演、告警、记忆、情绪和性能。`mental_state_replay.py` 可离线校准情绪，`emotion_action` 关联决策前状态与实际动作。
- PyInstaller 独立包支持 SQLite 初始化和 FastAPI 托管静态前端。新增 PostgreSQL COPY 迁移脚本、`/api/ready` 探针和 CI 集成测试。Railway 在发布前执行迁移。

### 行为变更

- 手动与调度推进共享 tick 写入事务。位置、步数、事件和场景更新失败时整体回滚。晨间计划与晚间反思各自原子写入，遥测失败仅告警。[事务边界](docs/ARCHITECTURE.md)。
- Web 合并并发快照与 pulse 读取，优化长列表、窄屏抽屉与键盘操作。舞台采用地块网格、像素精灵、正南 3/4 视角、可切换像素渲染和动态光影。Godot 自 2026-09-27 起冻结在 labs。
- React Three Fiber 适配 React 19.3，Three.js 与类型包对齐 0.185。开发数据库版本声明为 PostgreSQL 18.7。前后端使用 pnpm、uv 冻结安装。导演单次预算调整为 `$0.20`。
- 拆分持久化模块、前端地图组件与大型测试，补充页面级用户流和异步 fixture。项目约定统一到 [AGENTS.md](AGENTS.md)。

### 移除

- 移除 Web 舞台距离雾和四条悬空装饰道路。移除未完成的自由动作 consequence / state delta 链，业务动作由确定性规则裁决。

### 修复

- 修复居民出门时被新快照打断后困在邻楼边界的问题。停业和停电仅在明确收到 `RUN_TICK_IN_PROGRESS` 时有限重试。本地快照读取独立计时，暂停和倍速变更立即刷新缓存。
- 修复海面材质无渲染器导入、路边花带和咖啡杯 UV 问题。杯身修正限定原 GLB 哈希。旧花带缓存可单独升级。路径阻塞日志增加路段、起终点和障碍边界。自动化日志不再把零警告汇总计为警告。
- 余额不足时按实付金额记账，`settled < total_cents` 触发食物不足告警。删除运行时同步清理账本、治理与经济状态。运行质量评估与自动调度互斥。
- 修复首次轮询、时间线分页和迟到响应竞态。权限查询失败时界面只读。修复 Windows 启动、Git Bash 地址改写、Docker 开发依赖、Git hooks 和 CI 路径过滤。
- HTTP 日志保留路由模板，审核回退记录提案与耗时。修复带标签的 Prometheus 指标汇总，更新 DeepSeek V4.1 Flash 分时计价。

[联调结果](docs/engineering/INTEGRATION_TESTING.md) · [早期实验与模型成本](docs/experiments/UE_BASELINES.md#早期实验与成本)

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
