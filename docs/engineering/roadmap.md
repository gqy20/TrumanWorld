# Engineering Roadmap

本文档只保留进行中与规划中的工程路线。已完成的工作统一记录到 [CHANGELOG.md](../../CHANGELOG.md)；tick persistence 原子性、`run_tick` 拆分、day boundary 写入语义、scenario updater 事务规范、测试质量清理、世界舞台像素化首轮改造与维护性审计治理结果均已归档在该文件的 Unreleased 段。

## 1. 当前阶段

Phase 7（Jev 决策后端）已于 2026-09-26 暂缓：设计文档与本地实测已完成，但成本/延迟尚未成为实际瓶颈，优先级后移。重启条件见 §2。

当前焦点：**Phase 11 动态世界规则更新体系的 M3 实现准备**。M1–M2 已完成，当前 active overlay 已按 run 加载并合并进现有规则裁决链。下一步接入 Agent 提案和导演审核，不改变场景 bundle 中的基础规则。

2026-09-27 收敛决策：Phase 6 遗留的 Godot 线定案——**保留为 labs 隔离实验并冻结**，像素 voxel 舞台是主观察面（[GODOT_3D_CLIENT_SPIKE.md](GODOT_3D_CLIENT_SPIKE.md)）；[CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md) 已更新至 cognition 包拆分与心智层现状。

2026-10-06 立项：**Phase 9 对象经济系统**（账本 / 资产 / 市场 / 企业四层），设计文档 [product/FEATURE_ECONOMY.md](../product/FEATURE_ECONOMY.md)。定位是心智层之后的"传动轴"：接通经济 × 空间 × 心智 × 关系四个系统的交叉传导。M1（账本重构）不依赖需求层可先行；M2 启动前需完成 Phase 1.2 需求层范围评审。**M1 已于 2026-10-06 落地**（ledger_entries + cash_cents 迁移 + 转账语义，PG 迁移双向验证通过）。

2026-12-25 立项：**Phase 12 UE5 三维世界客户端**（AI-Native），三维观察面从 Three.js voxel 舞台升级为 UE5.9 独立客户端。M0–M2.0 已在分支 `feat/ue-world-runtime` 完成（环境自动化、资产/角色导入、单帧快照驱动）；与 Phase 11 M3 并行推进，见 §2 Phase 12。

同日完成需求层范围评审并立项 **Phase 10 心智模型需求层**（[product/FEATURE_NEEDS.md](../product/FEATURE_NEEDS.md)）：经济 M2 的启动前置已解除，推荐执行顺序 N1 → N2 → 经济 M2 →（N3 ∥ 经济 M3）。**N1 已于 2026-10-06 落地**（5 维慢衰减 + 有界满足 + 经济调制，并入 apply_mental_state 事务链）。

当前基线：

- 后端全量测试通过：`915 passed, 9 deselected`（含动态规则 M1–M2、LLM 自动审核和规则提案链路、经济账本 M1、需求层 N1/N2、资产市场 M2 测试）。
- 前端全量测试最近通过：`59 suites / 287 tests passed`。
- 后端全量测试无 coroutine `RuntimeWarning` summary。

## 2. Roadmap

### Phase 7: 认知分层（Jev System One 决策后端）

状态：**暂缓（2026-09-26）**。设计文档（[product/FEATURE_JEV_COGNITION.md](../product/FEATURE_JEV_COGNITION.md)）与本地端点实测（[operations/JEV_LOCAL_DEPLOYMENT.md](../operations/JEV_LOCAL_DEPLOYMENT.md)）已完成，随时可按 M1–M4 重启。

重启条件（满足其一）：

- reactor 的 LLM 成本/延迟成为实际瓶颈（居民规模 × run 时长超出预算或官方 API 限速 1,200 req/min）。
- 获得 GPU 资源，可自托管 kev / JevK5 做质量/成本 A/B。
- 需要数据不出域或去供应商依赖。

### Phase 8: 心智模型情感层（Mental State Phase 1.1）

状态：已立项（设计文档：[product/FEATURE_MENTAL_STATE.md](../product/FEATURE_MENTAL_STATE.md)）。

背景：

- 居民行为目前只有外部输入（制度、关系、记忆、治理关注度），没有内部心理状态；楚门觉醒弧线靠 `subject_alert` 阈值打分驱动，缺信念模型支撑。
- [world_design/MENTAL_STATE_MODEL.md](world_design/MENTAL_STATE_MODEL.md) 已定义情感/需求/认知三层结构，第一阶段只做情感层。
- 情绪更新是确定性代码（事件 → 增量规则表），与 cognition backend 无关，Jev 暂缓不影响本阶段。

目标：

- `Agent.status["mental_state"]["emotions"]` 结构化存储（4 基础情绪 + 唤醒度，valence/dominant 派生不存储）。
- tick 内事件驱动更新，走 subject_alert 同一条 scenario state updater 事务链（两条 tick 路径都挂载），随 tick 事务原子持久化。
- 派生摘要注入 reactor / planner / reflector 决策上下文；日界反思 mood 与快层对账。
- 前端 agent 详情页心智卡 + run_quality 情绪轨迹指标。

阶段（M1–M3 详见特性文档）：

- M1：状态与更新链——数据结构、`apply/persist_mental_state`、两条 tick 路径挂载、衰减、回滚测试。（已完成，`feat(sim): add mental state emotions update chain`）
- M2：上下文注入——`self_mental_state` 派生摘要、prompt 提示段、system.md 认知规则、日界对账。（已完成，纯函数收敛到 `app/sim/mental_state` 叶子模块以避免 sim ↔ scenario 循环导入）
- M3：可见与评估——前端心智卡、memory emotional_valence 透出、run_quality 情绪指标、基线对照。（已完成：`agents/mental-states` 批量端点 + run_quality `mental_state` 指标 + 心智卡 + 基线对照 run，见 [operations/MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md)）

准入与约束：

- mental_state 写入只 flush 不 commit，commit 归属 tick 事务（inline）或写事务（isolated）；回滚测试对齐 `test_tick_event_writer.py` 既有约定。
- 不新增迁移与外部依赖；`Agent.status` 键名避开已占用键（energy / suspicion_score / governance_attention_score / warning_count / observation_count）。
- 需求层、认知层、楚门怀疑信念化后置，本阶段不触碰。

背景：

- 当前 reactor 每 tick 每居民走一次完整 LLM 调用，成本与延迟限制居民规模与 run 时长。
- Jev（TypeSafe AI 的 System One 决策模型）返回类型化决策（Choice / Score / Noul + 置信度），不生成文本。
- 与现有 reactor / planner / reflector 的双过程划分天然对应：reactor 归 Jev，生成性工作（台词、计划、反思）归 LLM。
- 2026-09-26 本机（36 核 CPU、无可用 GPU）实测本地 laya 端点：单请求 P50 约 3s、串行吞吐约 0.33 req/s。本地端点定位为 M2 低频试点与开发调试，M3 性能基线走官方 API（见 [product/FEATURE_JEV_COGNITION.md](../product/FEATURE_JEV_COGNITION.md) §8、[operations/JEV_LOCAL_DEPLOYMENT.md](../operations/JEV_LOCAL_DEPLOYMENT.md)）。

目标：

- 新增 `jev` cognition backend，与 claude_sdk / langgraph / heuristic 并列，默认 backend 不变。
- 试点先行：导演观察者怀疑/连续性判断（低频、只读、可回落），先验证模型质量。
- reactor 决策走 Jev，行为质量与成本用 run_quality + LlmCall 遥测做 A/B 验证。
- 后续置信度路由：低置信决策升级 LLM；超 20 居民分片错峰。

阶段（详见特性文档 M1–M4）：

- M1：`cognition/jev/` client + registry / settings 接线，无行为变化。
- M2：导演观察者 Jev 评估试点，env 开关 + 规则版回落。
- M3：`JevAgentBackend` reactor + 台词策略 + A/B run 验收。
- M4：置信度路由 + 居民分片错峰。

准入与约束：

- 本阶段不新增持久化写入路径，决策层只读，写入仍走既有 tick persistence 事务。
- 每个新增外部调用必须保留失败回落（Jev 异常 → 规则版 / fallback intent），回落路径需有测试。
- state 序列化统一英文；计数、算术、时间与经济判断留在代码侧，不依赖模型。

### Phase 9: 对象经济系统（Economy Phase 1）

状态：**已立项（2026-10-06）**。设计文档：[product/FEATURE_ECONOMY.md](../product/FEATURE_ECONOMY.md)。

背景：

- 现有经济是费率制标量模拟（`EconomicStateService` 固定常数结算），钱凭空产生和消失，agent 之间零经济交互，长不出涌现。
- 空间与经济完全脱钩：location 没有主人，没有资产影响移动；而 activity 资源占用、per-agent speed、spatial manifest zone/plot 等接线点都已就绪。
- 心智层验证的"结构化状态 + tick 事务内确定性更新 + 上下文注入 + run_quality 指标"范式可直接复用；与心智层不同，本阶段需要新增表与 Alembic 迁移。

目标：

- 四层对象经济：账本（整数分、转账语义、全账户守恒）、资产（house/car/shop 绑定 location）、市场（挂牌/购买，成交价序列完整留存）、企业与雇佣（work 接企业账户、工资闭环、职位阶梯）。
- LLM 只出意图与定价，算术、合法性与状态变更由确定性代码执行；每个经济动作是显式用例，不做通用 delta 框架。
- 三条基座约束：市场数据可信念化存储、经济事件进既有 memory 类目、run_quality 从第一天带分布类指标（基尼/工资方差/换手率/因果链长度）。

阶段（M1–M4 详见特性文档）：

- M1：账本与守恒——`ledger_entries` + cash 整数分迁移 + 转账语义重构 + 守恒断言测试。玩法不变，纯地基。（已完成，`feat(sim): add ledger with transfer semantics`；settled 语义保住"现金不为负"既有行为，`cash` float property 保 API 零改动）
- M2：资产与市场——`assets` / `market_listings` + `list/cancel/buy` 确定性动作 + home 锚点 + 车速度系数 + 前端资产卡。（后端已完成，`feat(sim): add asset ownership and market listings`；结算排在消费之前保证余额一致，购房更新 home_location_id 列并派生 housing_security，market_summary 注入决策上下文；前端资产卡/市场视图随后补）
- M3：企业与雇佣——`businesses` / `employments` + work activity 接企业账户 + 工资闭环 + 消费改流 + 职位阶梯与日界晋升。
- M4：指标与调优——run_quality 经济指标组 + 导演经济事件（税收/补贴）+ 对照 run 与调参。

准入与约束：

- 新增写入路径以事务回归测试为准入条件（对齐 `test_tick_event_writer.py` 约定）；经济写入只 flush 不 commit，日界晋升/裁员走日界独立事务。
- 金额一律整数分，LLM 输出金额经代码解析校验，校验失败按动作被拒处理。
- M2 启动前完成 Phase 1.2 需求层范围评审（经济动机侧接口，见特性文档 §3.2）。
- 旧 run / economy-off scenario 显示空态，不做 ledger 回填；`EconomicEffectLog` 只读保留。
- 职位阶梯、初始资产分配、地块稀缺度是 scenario 内容层资产（yml），平台代码不含具体世界经济参数。

### Phase 10: 心智模型需求层（Mental State Phase 1.2）

状态：**已评审立项（2026-10-06）**。设计文档：[product/FEATURE_NEEDS.md](../product/FEATURE_NEEDS.md)。

背景：

- 情感层（Phase 8）已落地快层情绪，但居民没有持续性内在匮乏：rest / work 选择缺少长期驱动，planner 日计划不反映需求状态；模型文档 §6 预留的 `dominant_need` 摘要字段无数据来源。
- 经济 M2（资产与市场）的动机侧依赖需求层：买房 / 消费动作的意义来自安全 / 生理需求匮乏，`market_summary` 与 `dominant_need` 在决策上下文会合后动机链才成立。
- 经济 M1 落地后，调制所需的经济事实（food_security / housing_security / cash_cents）已全部可读。

目标：

- `Agent.status["mental_state"]["needs"]` 5 维马斯洛满足度（dominant_need 派生不存储），零迁移。
- 慢衰减 + 有界满足的确定性更新链，衰减率受经济事实调制（只读经济状态，不写）；并入既有 `apply_mental_state` 事务链，两条 tick 路径自动继承。
- `dominant_need` / `need_pressure` 合并进既有 `self_mental_state` 摘要注入决策上下文（不新增字段、不做需求→行为硬编码）。
- 前端心智卡需求条 + run_quality needs / need_action 指标 + 离线回放校准 + 基线对照。

阶段（N1–N3 详见特性文档）：

- N1：状态与更新链——needs 结构、`advance_needs` 纯函数（衰减/满足/经济调制）、并入 apply_mental_state、seed 覆盖、`capabilities.needs` 门控、回滚测试。（已完成，`feat(sim): add needs decay and satisfaction chain`；衰减率/满足强度为回放校准前初值）
- N2：上下文注入——derive_mental_state_summary 扩展 dominant_need / need_pressure、prompt 提示段、system.md 认知规则。（已完成，`feat(sim): inject dominant need into decision context`；仅当 needs 数据存在时注入，旧 run 摘要不变）
- N3：可见与评估——前端需求条、run_quality 指标、回放校准、基线对照（对照 run 建议在经济 M2 落地后合并执行）。

准入与约束：

- 沿用情感层全套纪律：只 flush 不 commit、回滚测试对齐 `test_tick_event_writer.py`、确定性（heuristic 可跑）、不新增迁移与外部依赖、不新增事件分类器。
- 动力学天然有界（衰减制造匮乏 + 目标逼近式满足 + 单 tick 增量上限），情感层饱和教训直接适用；参数经离线回放校准后才进基线。
- 经济调制只读 `AgentEconomicState`（每 tick 单次批量查询）；economy-off / 旧 run 时调制系数为 1，需求层独立可跑。
- self_actualization v1 只衰减不满足（无事件源）；认知层、群体需求、日界对账回写不做。

排期关系：N1 / N2 不依赖经济 M2，可先行；经济 M2 启动前需 N2 完成（动机侧接口）。推荐顺序 **N1 → N2 → 经济 M2 →（N3 ∥ 经济 M3）**。

### Phase 11：动态世界规则更新体系

状态：**M1–M2 已完成，M3 实现中（2026-12-20）**。

#### 设计决策

Phase 11 解决的问题是“世界规则能否在运行中演化”，不是让 Agent 直接改写规则文件或执行任意规则代码。

- 场景 bundle 中的 `rules.yml`、`policies/default.yml` 和 `constitution.md` 是**不可变基础规则层**，用于基线、复现和跨 run 一致性。
- 每个 run 增加**动态规则覆盖层**，只保存经过校验的白名单模板和参数。
- Agent 可以提交规则提案，但不能直接启用、删除基础规则或创建新的动作类型 / fact 类型。
- 默认由导演智能体审核中高风险提案；低风险、短 TTL 的模板可以在显式实验开关下自动审核。
- 动态规则只影响生效后的 tick，必须可过期、可撤销、可审计，不能追溯改写历史事件。

动态规则的第一批允许范围：

- 临时关闭或开放地点
- 临时停电和设施限制
- 指定动作的风险等级调整
- 观察、警告、阻止阈值的有限调整
- 角色 / 地点 / 时间范围内的临时限制
- 活动可用性和资源限制

第一阶段明确不做：

- 任意 DSL 或 Python 规则执行
- 动态创建新的 action type、fact namespace 或持久化字段
- Agent 直接修改其他 Agent 的状态
- 规则追溯生效或永久写入基础 bundle
- 无审核的大范围经济、身份、世界时间修改

#### M1：动态规则数据模型与生命周期

状态：**已完成**。

目标：把当前 `world_effects` 的临时语义收敛到可审计的动态规则模型。

- 新增 `RuleProposal`、`RuleOverlay`、`RuleDecisionLog` 持久化模型及 Alembic 迁移。
- 定义 `draft → pending_review → approved / rejected → active → expired / revoked` 生命周期。
- 每条 overlay 保存模板 ID、参数、scope、优先级、风险等级、start_tick、end_tick、来源事件和审批信息。
- 基础规则只读，动态层只能追加或覆盖白名单 policy 语义。
- 先实现关闭地点、停电、临时 action restriction 三个模板。

已完成：三张生命周期表、Alembic 迁移、白名单模板校验、状态转换、TTL、scope、撤销、过期、审计日志和事务回滚测试。M1 服务只 flush，不拥有外部 commit。

准入条件：模型校验、状态机、主键唯一性、过期和撤销测试，以及最终 commit 失败时的整组回滚测试。以上条件已满足。

#### M2：规则合并与 tick 运行时接线

状态：**已完成**。

目标：让动作裁决稳定地消费“基础规则 + 当前有效 overlay”。

- 新增 `EffectiveWorldRules` 或等价的合并服务，明确基础规则、动态 policy 和 active overlay 的优先级。
- rule evaluator 继续只消费统一 facts，不把 overlay 逻辑散落到各个 action resolver 分支。
- overlay 必须按 run 隔离，不能污染其他 run 或全局 bundle cache。
- 过期和撤销在每个 tick 读取时生效，不能改变历史事件。
- 规则裁决 payload 增加 overlay ID / version，timeline 能解释命中的动态规则。
- 保留现有 `world_effects` 读取兼容层，迁移完成后再逐步收口到 `policy.*`。

已完成：基础规则保持不变，active overlay 按 run 惰性加载，模板投影为 policy / dynamic rule，裁决结果暴露 `matched_overlay_ids`，过期 overlay 不参与裁决，空 run 不增加动态规则查询开销。

准入条件：基础规则回归、overlay 优先级、冲突裁决、TTL、撤销、run 隔离、缓存失效和 heuristic 全链路测试。以上条件已满足。

#### M3：Agent 提案与导演审核

状态：**实现中**。

目标：把 Agent 行为转化为受控的制度提案，而不是直接改规则。

- 新增 `propose_rule` 作为内部提案能力，不能作为直接世界状态动作执行。
- 提案只能引用白名单模板，参数必须经过代码校验和范围裁剪。
- Agent 的行为事件、治理记录、冲突频率和地点热度可以作为提案证据。
- 导演智能体负责中高风险提案的审核、目标范围裁剪和有效期决定。
- 人工导演 API 保留最终覆盖、拒绝、撤销和提前过期能力。
- 低风险模板增加独立配置开关，默认关闭自动批准。

已完成：`propose_rule` 事件意图、tick 事务内提案落库、pending review 状态、导演控制台查询 / 审核 / 激活 / 撤销 API，以及 `TRUMANWORLD_DYNAMIC_RULE_PROPOSALS_ENABLED` 显式开关。所有风险等级现在都走自动审核，优先调用当前 LLM 配置进行结构化导演判断，模型不可用或返回非法结果时回退到确定性自动批准，不阻塞世界运行。`TRUMANWORLD_DYNAMIC_RULE_AUTO_REVIEW_ENABLED` 和 `TRUMANWORLD_DYNAMIC_RULE_LLM_REVIEW_ENABLED` 控制这两层开关。

准入条件：提案越权拒绝、风险等级路由、导演失败回落、重复提案限流、人工撤销和审计链测试。

#### M4：可观测性、前端和实验评估

目标：让规则变化可以被观察、解释和进行对照实验。

- 增加 run 级动态规则查询、提案列表、审核记录和 active overlay API。
- Director Console 增加提案审核、规则当前版本、剩余 TTL、影响范围和撤销入口。
- timeline 展示“哪个事件 / 哪个导演决策导致规则生效”。
- run quality 增加 overlay 数量、批准率、平均持续时间、命中次数、阻断率和撤销率。
- 完成 base-only、director-mediated、experimental-auto 三档对照 run。

#### Phase 11 约束

- 单个 run 设置活跃 overlay 数量、单 tick 变更数量和提案频率上限。
- overlay 必须限制 scope、risk level 和最大 TTL，高风险规则不能自动批准。
- 同一 scope 的冲突 overlay 必须有确定的优先级和拒绝理由。
- 规则更新不能绕过现有 `ActionResolver`、治理执行和 tick persistence 事务边界。
- LLM 只负责提案理由和审核判断，规则匹配、范围裁剪、时间、计数和状态变更全部由确定性代码完成。
- 所有动态规则写入都要有事件、审计记录和回滚测试。

#### 规模与排期估算

以下估算以现有规则引擎、director、governance 和 `world_effects` 复用为前提：

- M1：后端约 800–1,500 行，含迁移和模型测试。
- M2：后端约 1,200–2,000 行，含运行时合并和回归测试。
- M3：后端约 1,000–1,800 行，含提案、审核和限流测试。
- M4：后端与前端约 2,000–4,000 行，含 API、控制台和评估指标。
- 测试、文档和迁移合计约 2,000–4,000 行。

第一版总变更量预计约 **7,000–13,500 行**。先做 M1 + M2 可以在不引入 Agent 提案的情况下验证核心运行时，预计是 2–4 个工程周。M3 + M4 再增加约 3–6 个工程周，实际取决于导演智能体审核质量和前端审核流程范围。

推荐执行顺序：**Phase 11 M1 → M2 → 经济 M3 → Phase 11 M3 →（Phase 11 M4 ∥ 经济 M4）**。M1、M2 不依赖 Jev，也不依赖认知层。

### Phase 12：UE5 三维世界客户端（AI-Native）

状态：**M0–M2.0 已完成（分支 `feat/ue-world-runtime`，2026-12-25），M2.1 起规划中**。操作手册见 [UNREAL_AUTOMATION.md](UNREAL_AUTOMATION.md)，流程规范与架构决策见 [UNREAL_AI_NATIVE_WORKFLOW.md](UNREAL_AI_NATIVE_WORKFLOW.md)。

#### 背景与定位

- 三维观察面升级为 UE5.9 预编译引擎 + Windows C++ 客户端；**Python 仿真是唯一事实源，UE5 只做表现**——居民身份、记忆、关系、经济、活动、世界时间全部以后端为准，UE 不复制社会决策、不写数据库。
- 开发方式定位 AI-Native：AI 经统一 CLI `tools/unreal/ue.py` 完成 编译 → 资产/角色导入 → 场景生成 → 运行 → 测试 → 截图 → 诊断 的无人值守闭环，不依赖人工编辑器操作。**日志体系（run 归档 + events.jsonl + TW_ 标记）与静默失败判负是每个阶段的准入条件。**
- 与既有观察面的关系：Godot 线维持冻结（labs）；Three.js voxel 舞台保留为 Web 观察面，UE 客户端达到可替代水平前不删除。
- 本机基线：UE 5.9（`G:\EPIC\UE_5.9`）、VS2026（MSVC 14.52，非首选版本但实测可编译）、Blender 5.2 LTS、RTX 4060 Laptop 8GB。性能预算按此规划。

#### 已交付（feat/ue-world-runtime）

| 阶段 | commit | 内容 |
|---|---|---|
| M0 基础设施 | `534dbbf` | TrumanWorldUE C++ 工程、ue.py 多阶段 CLI、引擎/工具链发现与验证 |
| 日志体系 | `28ef3bf` | 每次执行独立 run 目录、events.jsonl 结构化事件、错误级行即使退出码 0 也判失败 |
| M1 编辑器自动化 | `534dbbf` | Python Commandlet 生成/检查沙盒地图，重复生成幂等（world.json 逐字节一致） |
| M1.5 静态资产 | `534dbbf` | catalog 三源盘点；Interchange 导入 5 个 Web GLB 为原生 StaticMesh（顶点色材质 + 盒碰撞） |
| M1.6 骨骼人物 | `17bb846` | Blender 生成 6 角色、按骨架合并导入、108 段动画逐段校验、运行时 idle/walk/talk 播放-暂停-恢复抽测 |
| M2.0 快照驱动 | `afe4b5a` | FastAPI 测试客户端采集 narrative_world tick0 快照 → snapshot.py 投影（米→厘米轴映射、入口关联、重合偏移）→ C++ 运行时生成 7 地点/15 路段/6 居民并离屏截图；后端契约测试锁定 fixture |
| M2.1 多帧回放 | `feat(unreal): 多帧回放驱动居民移动与相遇交谈` | replay.py 帧序列校验（tick/集合/暂停/速度/朝向）→ C++ 30Hz 回放秒插值与状态机（walk↔talk↔idle、暂停不冻结交谈）→ 两次回放逐字节一致 + 三时刻截图；TW_FRAME/AGENT/POSITION_DRIFT 诊断 | FastAPI 测试客户端采集 narrative_world tick0 快照 → snapshot.py 投影（米→厘米轴映射、入口关联、重合偏移）→ C++ 运行时生成 7 地点/15 路段/6 居民并离屏截图；后端契约测试锁定 fixture |

当前能力边界：narrative_world 单帧快照与合成多帧回放；无实时连接、无打包。展示层已知简化（后续阶段消除）：商场复用咖啡馆模型、路段为示意带、重合居民横向排开、建筑剖面退让 215cm。

#### 后续阶段

- **M2.1 多帧回放**：**已完成**（`feat(unreal): 多帧回放驱动居民移动与相遇交谈`）——同一 run 连续快照序列驱动同一批 Actor。Python 侧校验（tick 严格递增、Run/路网/地点/角色集合不变、暂停期间位移为零、速度超限告警、`paused` 且 activity=talk 时保持交谈动画、移动帧朝向按位移向量推导）；C++ 侧按回放秒插值位置与朝向。新增 `TW_FRAME_BEGIN/APPLIED`、`TW_AGENT_POSITION/TRANSITION`、`TW_ANIMATION_CHANGED`、`TW_POSITION_DRIFT` 诊断；高频位置走状态变化 + 异常触发记录，避免逐帧刷日志。演示 fixture 必须与真实历史数据显式区分。验收：Alice/Bob 沿路移动 → 相遇暂停交谈 → 各自离开，同一数据两次回放结果一致，多时间点截图为证。
- **M2.2 Live 连接**：HTTP 轮询 `GET /runs/{id}/world`，重复快照幂等、断线重连、地图版本漂移拒载。
- **M2.3 生成式资产（Tripo）**：CLI 优先于 SDK（已装 tripo-cli 0.5.1，国内区 cn profile，余 600 积分）；准入 = dry-run 计划 + 余额/预算上限 + 任务 ID 记录 + 候选缓存；扩展 PBR 导入（贴图/UV/材质槽/纹理上限）。首批 5 件基准道具（咖啡机/杯子/椅子/盆栽/电视机）预算 ≤200 积分，H3.1 图生含贴图约 30 积分/次（¥2.1）。风格约束复用 `art/prompts/style.yml`，图生 3D 优先于文生。
- **M2.4 Smart Objects 交互锚点**：scenario 的 zone / interaction_slots 映射为 UE 交互点与占位语义，可进入建筑替代剖面退让。
- **M3 Living Town**：StateTree 表现状态机（后端出意图、UE 出执行）、寻路表现、对话朝向、昼夜。
- **M4 AI 导演镜头**：事件重要性 + 关系数据驱动的机位选择（God/跟随/叙事/监视模式），复用 director 层。
- **M5 PCG 小镇生成**：语义场景描述 → 确定性布局 → PCG 实例化。
- **M6 Windows 打包与性能基线**：独立发行包、8GB 显存下的居民规模基线。

#### 准入与约束

- 事实源边界：UE 不写数据库、不产生社会事实；一切表现层偏移（排开、退让）只存在于渲染，不回写后端。
- 每阶段独立 commit，全流程 `check` 通过 + 截图为证；"进程正常退出"不等于"画面正确"。
- `Content/Generated/` 为可重建目录，生成物不手改、不提交；新资产先过 catalog 再入库。
- 外部生成服务（Tripo 等）默认 dry-run，正式提交前预估积分并在预算内；上传项目素材前需确认授权边界。
- LFS 遗留：18 个原始模型对象远端 404，只能经脚本重建（Blender 重建能力已验证），重建产物不得冒充原始文件入库。
- 每名角色独立 UE Skeleton，跨角色动画复用需先验证骨架兼容性。

### 未排期候选（Phase 6 遗留）

- 像素精灵升级为 MMX 管线生成的手绘风帧（当前为程序稿），或补 4 方向精灵。
- 建筑立面细节（招牌、窗台灯串）与更多街道家具密度。
- 天气表现（雨、云影）与昼夜过渡的像素化氛围。
- 像素硬边 UI 语言扩展到舞台以外的控制台页面。
- 经济事实的舞台像素呈现（房产名牌、门口停车、招聘告示），与像素精灵升级同批处理（Phase 9 特性文档 §7 明确后置）。

## 3. 执行节奏

每个阶段按这个节奏推进：

1. 先写失败测试。
2. 最小实现让测试通过。
3. 跑相关测试。
4. 跑格式与静态检查。
5. 对核心事务边界变更跑后端全量。
6. 用 Conventional Commits 提交。

推荐提交粒度：

- `test(sim): cover run tick rollback behavior`
- `refactor(sim): extract tick persistence coordinator`
- `refactor(scenario): make state updater transaction aware`
- `test(store): await async session commits`
- `docs(engineering): update persistence refactor roadmap`

## 4. 近期优先级

P0:

- 保持事务回归测试作为新增写入路径的准入条件。

P1:

- Phase 12 UE 客户端 M2.1 多帧回放（与 Phase 11 M3 并行，互不依赖；完成后 UE 线优先做 M2.2 Live 连接）。
- Phase 11 M3 动态规则提案与导演审核，先于企业经济闭环落地。
- 经济 M2 前端收尾（agent 详情资产卡 + 市场挂牌视图，消费 `GET /runs/{run_id}/market`），随后启动 M3（企业与雇佣）。
- 经济 M2 落地后跑一轮带市场的观察 run：验证挂牌/成交是否自然出现，为 M4 对照积累基线。
- Phase 9 经济 M2 的启动前置已就绪：需求层范围评审完成（2026-10-06），住房/食物需求与买房/消费的动机接口定案为"经济调制只读 + dominant_need 上下文注入"；M2 等 N2 完成后开工。
- 继续观察 day boundary 是否需要独立重试任务。

P2:

- 用更长的 run 积累 emotion_action 指标样本：talk 相关性的置信区间仍宽（每组仅 4-5 个 talk 样本）；指标已就绪，随日常评估自动积累。

P2:

- 将已归档阶段的工程经验沉淀到贡献指南或开发文档。
- 前端按第 5 节测试边界继续补关键页面级用户流测试（run 概览页、agent 详情页尚未覆盖）。

## 5. 工程约定（从已归档阶段沉淀）

- 新增写入路径以事务回归测试为准入条件。
- 新增 scenario updater 继续遵守 no-commit / persist 独立入口拆分；新增 seed 策略补失败回滚测试。
- 长文件治理：新增功能沿用 helper / 主题文件边界；行为主题测试文件超过约 1000 行时按主题拆分。
- 默认后端测试命令排除 `integration`；真实 SDK / PostgreSQL 测试使用 `make backend-integration-test`。

前端测试边界：

- 页面级用户流测试放在 `frontend/app/__tests__/`，优先覆盖 route entry、provider 数据流、URL 状态变化和用户可见结果；复杂渲染 runtime 可用轻量 mock，避免测试耦合 canvas / Phaser 生命周期。
- 普通 React 组件测试放在就近 `frontend/components/__tests__/`，覆盖 props、可访问操作、空态、错误态和业务分支。
- Phaser 测试按 helper 边界拆在 `frontend/components/phaser/__tests__/`。
- 新增 UI 或可视化逻辑时，优先补"用户能看到或触发的结果"；只有纯计算、Phaser 节点同步、纹理生成这类无法经 DOM 稳定验证的逻辑，才落到 helper 单元测试。

## 6. Done 定义（当前轮）

Phase 9 完成的判断标准（详见特性文档 §1 验收口径与 §6 验收场景）：

- M1：全账本守恒——任意 tick 结束后除显式 system 账户外全账户净变化为零，守恒断言进入事务回归测试；cash 完成整数分迁移。
- M2：完整的"挂牌 → 购买 → 所有权转移 → 搬家 → 通勤变化"链路可在事件流与账本中回放；同 tick 抢购先到先得有测试；车的速度系数生效可观测。
- M3：企业发不出工资时出现欠薪事件与连锁状态变化（employment arrears、情感层增量、memory 落库）；晋升为"代码资格检查 + owner 决策"两段式且有落选事件链路。
- M4：run_quality 输出基尼系数、工资方差、换手率、因果链长度指标；economy-on/off 对照 run 完成（每档 ≥2 组，方法复刻 MENTAL_STATE_BASELINE_RUN.md），分化趋势可解释且非人为写死。
- 全程：heuristic 后端可跑通全部确定性路径；LLM 不做任何算术终审；新增写入路径全部有事务回归测试。

Phase 7 完成的判断标准：

- M1：`cognition/jev/` client 与 registry / settings 接线完成，默认 backend 不变，fake transport 单测覆盖，无行为变化。
- M2：导演观察者 Jev 评估试点可用 env 开关启用，Jev 失败回落规则版有测试，并产出与规则版的分歧率数据。
- M3：reactor 走 Jev 的 A/B run 完成验收——action-type entropy 不低于 heuristic、相对 claude_sdk 基线下降不超过 15%、成本与延迟达标（门槛见特性文档 §1 / §6）。
- M4：置信度路由与分片错峰上线，路由比例可经遥测观测。
- 全程不新增持久化写入路径；每个新增外部调用保留失败回落并有测试。

Phase 11 完成的判断标准：

- M1：**已完成**。基础规则保持只读；动态 overlay 具备完整生命周期、scope、TTL、撤销和审计记录；写入失败会整组回滚。
- M2：**已完成**。同一动作的有效裁决由基础规则与 active overlay 确定性合并得到；overlay 按 run 隔离，过期 / 撤销不影响历史事件；裁决 payload 能指出命中的 overlay ID。
- M3：Agent 只能提交白名单模板提案；默认由导演智能体审核中高风险提案；导演失败会回落到拒绝或保持现状；人工导演可以撤销和提前过期。
- M4：控制台可查看提案、审核、active overlay、TTL、影响范围和撤销记录；run quality 输出批准率、命中次数、阻断率和撤销率；base-only / director-mediated / experimental-auto 三档对照 run 可复现。
- 全程：heuristic 后端可运行全部确定性路径；动态规则不能创建任意 action、fact 或代码执行路径；新增写入全部有事务回归测试。
