# Backlog

> 本页保留产品需求和历史勾选记录。当前排期以[工程路线图](../engineering/roadmap.md)为准，交付情况见[变更记录](../../CHANGELOG.md)。

- 类型： `product`
- 版本： `v0.1.0`
- 最后更新： `2026-12-27`

## 已交付记录

- [x] **居民自主互动与 UE 导演演示**。已支持跨日约定、受阻改约和离线策略对照。UE 支持公开时间线、干预回执和运行控制。[联调记录](../engineering/INTEGRATION_TESTING.md)区分模拟实验与实机验收。

- [x] **Voxel 2.5D Phase 1：Plot / Parcel System**
  - [x] 抽离 `VoxelPlot`、plot layout、入口和 agent anchors
  - [x] 默认 narrative / campus 场景布局无重叠测试
  - [x] renderer 使用 plot 输出，保持地点和角色点击链路
- [x] **可靠性收口**
  - [x] 修复 pulse 首次轮询、时间线筛选分页和迟到响应覆盖
  - [x] 修复 run 删除时治理/经济数据清理
  - [x] 增加数据库 readiness，生产环境强制写操作密码
  - [x] 修复 Docker、hooks、CI 和 Railway 配置漂移

- [x] **心智模型 Phase 1.1：情感层（已完成首轮）**
  - [x] M1: 状态与更新链 - `mental_state.emotions` + 两条 tick 路径挂载 + 回滚测试
  - [x] M2: 决策上下文注入 - `self_mental_state` 派生摘要 + prompt 提示段 + 日界反思对账
  - [x] M3: 可见与评估 - 前端心智卡 + run_quality 情绪指标 + memory emotional_valence 透出
  - [x] 基线对照 run - 已执行三轮（2026-10-01）：情绪系统健康（饱和根除、事件-情绪语义成立）；行为分布层效应在 run-to-run 方差内未证实（v2 的 +12.6% 为单组方差假象），见 [MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md)
  - [x] 情绪增量表调参 - 目标逼近式动力学 + 离线回放校准（α=0.5、快衰减、listen/talk 分层）；回放指标：顶格率 31.2%→0%、信息区间 61.3%→98.9%
  - [x] 逐居民情绪-动作关联指标 - run_quality `emotion_action` 指标已落地（决策前情绪 × 当 tick 动作，含 mood 动作率与相关系数）；先导分析确认信号存在（arousal→rest 负相关两轮一致），见 [MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md) §4ter
  - 设计：[FEATURE_MENTAL_STATE.md](FEATURE_MENTAL_STATE.md)

## Todo (P1)

<!-- 高优先级 -->

- [ ] **P1: 关系记忆与受阻后的社交**。验证熟人能否延续话题，咖啡馆停电后能否协商替代地点或改约。允许有依据的取消，分别记录提议、接受和实际到场。
- [ ] **P1: 结构化心智模型（Phase 1.1 情感层已完成首轮，见 [FEATURE_MENTAL_STATE.md](FEATURE_MENTAL_STATE.md)）**
  - [ ] **P1: 需求层已评审立项（2026-10-06，设计：[FEATURE_NEEDS.md](FEATURE_NEEDS.md)）**
  - [x] N1: 状态与更新链 - `mental_state.needs` 5 维慢衰减 + 有界满足 + 经济事实只读调制 + `capabilities.needs` 门控 + 回滚测试（零迁移；已落地 2026-10-06，衰减/满足参数为回放校准前初值）
  - [x] N2: 上下文注入 - dominant_need / need_pressure / dominant_need_satisfaction 合并进 self_mental_state 摘要（仅 needs 存在时注入）+ prompt "最迫切需求"行 + system.md 需求条款（已落地 2026-10-06）
  - [ ] N3: 可见与评估 - 前端心智卡需求条 + run_quality needs / need_action 指标 + 离线回放校准 + 基线对照（建议在经济 M2 后合并执行）
  - N1/N2 与经济 M2 后端已落地，待联验需求和市场视图。
  - [ ] **P3: 认知层未实现** - 尚无 `CognitionState`、议题态度和信息暴露更新（含楚门怀疑信念化，模型设计 Phase 2）

- [ ] **P1: 对象经济系统（Phase 9，后续工作见 [FEATURE_ECONOMY.md](FEATURE_ECONOMY.md)）**
  - 目标：从费率制标量经济升级为账本 / 资产 / 市场 / 企业四层对象经济；LLM 只出意图，算术与合法性由确定性代码守恒
  - [x] M1: 账本与守恒 - `ledger_entries` + cash 整数分迁移 + 转账语义重构 + 守恒断言测试（纯地基，玩法不变；已落地 2026-10-06）
  - [x] M2: 资产与市场（后端）- `assets` / `market_listings` + `list/cancel/buy` 确定性动作 + home 锚点 + 车速度系数 + market_summary 注入 + seed 初始资产 + `GET /runs/{id}/market`（已落地 2026-10-06）
  - [ ] M2 前端收尾: agent 详情资产卡 + 市场挂牌视图（消费 market 端点）
  - [ ] M3: 企业与雇佣 - `businesses` / `employments` + work 接企业账户 + 工资闭环 + 消费改流 + 职位阶梯与日界晋升
  - [ ] M4: 指标与调优 - run_quality 经济指标组（基尼 / 工资方差 / 换手率 / 因果链长度）+ 导演经济事件 + 对照 run
  - 依赖与耦合：M2 启动前置的需求层范围评审已完成（2026-10-06，[FEATURE_NEEDS.md](FEATURE_NEEDS.md)），M2 等需求层 N2 上下文注入完成后开工；消化本文件"前端治理/经济能力"P1 中的 economic summary 欠账
  - 注意：本特性需要新增表与 Alembic 迁移（与心智层"不新增迁移"约束不同，设计稿 §2 已说明理由）

- [ ] **P1: 记忆系统仍需继续收敛**
  - [x] **importance 基础计算已落地** - 事件 importance、主观 importance、`memory_category` 与基础 consolidation 已有实现
  - [ ] **P2: 记忆过期机制仍偏弱** - 当前主要依赖 category/consolidation，没有真正的 TTL、遗忘或强衰减清理
  - [ ] **P2: 语义记忆缺失** - 目前以 episodic / daily plan / daily reflection 为主，没有独立 `semantic` memory
  - [ ] **P2: 记忆膨胀** - 对话与例行行为长期运行后仍可能累积大量 memory
  - [ ] **P2: 检索与排序仍可继续优化** - 现在已可按 importance 排序，但缺更强的检索策略和压缩策略
  - [ ] **P3: 每日反思内容重复** - 反思内容仍有模板化和主题重复的问题

- [ ] **P1: 导演注入分层模型未正式定型**
  - [x] **P1: Layer 2 上下文注入层已是当前主链路** - 广播、活动、关闭地点、停电等导演事件已可进入 agent 侧上下文和世界效果
  - [ ] **P1: Layer 1 强制世界层仍未正式展开** - 更强的地点依赖、设施约束与世界事实修改仍需进入仿真规则
  - [ ] **P1: 当前阶段暂停扩展强制世界规则** - 在没有更完整地点运营/设施依赖模型前，先不要把“咖啡厅必须有电才能营业”这类硬规则做深
  - [ ] **P1: 手动导演测试优先覆盖上下文注入链路** - 先验证 Truman/cast 在收到停电、广播、关闭地点等上下文后的行为变化
  - [ ] **P2: 后续再恢复世界规则层设计** - 当手动注入验证充分后，再补地点可用性、动作拒绝、设施依赖等真实仿真规则

- [ ] **P1: 前端导演控制台尚未完整接入后端治理/经济能力**
  - [ ] **P1: director cases / restrictions 缺少稳定运营视图**
  - [ ] **P2: agent economic summary 尚未进入 agent 详情页**
  - [ ] **P2: 治理与经济反馈缺少统一前端信息架构**

- [ ] **P2: Jev 决策后端（分层认知）— 2026-09-26 暂缓**
  - 状态：设计文档（[FEATURE_JEV_COGNITION.md](FEATURE_JEV_COGNITION.md)）与本地 laya 端点实测已完成，随时可按 M1–M4 重启
  - 重启条件：reactor 成本/延迟成为实际瓶颈、获得 GPU 资源自托管 kev/JevK5、或需要数据不出域
  - [ ] M1: cognition/jev client 与 registry / settings 接线 - 无行为变化，fake transport 单测
  - [ ] M2: 导演观察者 Jev 评估试点 - env 开关 + 规则版回落，验证决策质量
  - [ ] M3: reactor 动作决策走 Jev - A/B 对照 run_quality 与 LlmCall 成本
  - [ ] M4: 置信度路由与居民分片错峰
