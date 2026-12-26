# 对象经济系统：账本、资产、市场与企业（Economy Phase 1）

状态：已立项（落地设计稿；世界规则内容层的第一个实际用户，总纲见 [WORLD_RULE_SYSTEM.md](../engineering/WORLD_RULE_SYSTEM.md)）。

## 1. 目标

把经济层从"发工资式"的标量模拟升级为**对象经济**：钱有账本、物有主人、交易有对手方、工作有真实雇主。第一期做四层：

1. **账本（Ledger）**：每一笔资金流动都是 `(from_account, to_account, amount, reason, tick_no)` 的守恒记录，钱不再凭空产生或消失（导演注入除外，且注入本身入账）。
2. **资产（Assets）**：房子、车、店铺成为一等对象，绑定空间锚点（location / plot / zone），所有权可转移。
3. **市场（Market）**：agent 之间可以挂牌出售、议价购买资产；价格由 agent 自主设定，成交价序列完整留存。
4. **企业与雇佣（Business / Employment）**：business 绑定真实 location，work 动作在企业场所发生、工资从企业账户支付、职位阶梯支持晋升；`employment_status` 从字符串标签变成真实雇佣合约。

设计原则：**LLM 只负责选择与定价意图，一切算术、合法性检查与状态变更由确定性代码执行并守恒**。每个经济动作都是显式的、带事务回归测试的确定性用例——不做通用"任意动作 → 任意 delta"框架（自由动作 consequence 链已被移除，教训见 CHANGELOG）。

验收口径（M3 完成时校准）：

- 全账本守恒：任意 tick 结束后，除显式 system 账户（导演注入/税收）外，所有账户净变化为零；守恒断言进入事务回归测试。
- 一次完整的"挂牌 → 购买 → 所有权转移 → 搬家 → 通勤变化"链路可在事件流与账本中完整回放。
- 企业发不出工资时，雇佣关系与居民状态出现可观测的连锁变化（欠薪 / 裁员 / 情绪反应）。
- 经济指标（基尼系数、工资方差、资产换手率）进入 run_quality，对照 run 显示分化趋势非人为写死。

预期涌现（观测目标，非实现目标）：财富分化、通勤-房价权衡链（买车 → 郊区化）、失业级联（企业破产 → 情绪 → 行为改变）、职位稀缺引发的职场政治、劳动力价格信号。宏观现象的评估方法见 §4.7 与 §8。

## 2. 背景：现状与差距

- 现有经济是**费率制标量模拟**：`EconomicStateService`（`backend/app/sim/economic_state_service.py`）按固定常数结算——work tick 加 `DEFAULT_WORK_INCOME=10.0`、每 tick 扣 `DAILY_LIVING_COST/HOUSING_COST/FOOD_COST`。钱由系统凭空发放和蒸发，agent 之间零经济交互。
- `AgentEconomicState`（`backend/app/store/models.py`）只有 `cash / employment_status / food_security / housing_security` 四个标量；`housing_security` 是 0–1 浮点数而非真实住房。`EconomicEffectLog` 已记录 delta，是账本的雏形，但没有对手方概念。
- **空间与经济完全脱钩**：`Location` 有 `location_type / capacity / attributes`，activity 系统已有资源占用语义（`waiting_for_resource` / `claimed_resource_id`），movement 已是 per-agent `speed`（米/秒），spatial manifest 已有 district / zone / plot 结构——但没有任何 location 有主人，没有任何资产影响移动。
- 动作面收敛为 `move / talk / work / rest` + activity 控制（`action_resolver.py` 的 `SUPPORTED_ACTIONS`），CHANGELOG 明确"后续业务动作以确定性用例重新设计"——本特性即该承诺的兑现。
- 已有可复用的落地范式：心智层（[FEATURE_MENTAL_STATE.md](FEATURE_MENTAL_STATE.md)）验证了"结构化状态 + tick 事务内确定性更新 + 决策上下文注入 + run_quality 指标"的完整路径；scenario updater 的 `apply_* / persist_*` no-commit 拆分与事务回归测试准入是硬约束。
- 与心智层不同：本特性**需要新增表与 Alembic 迁移**（资产、账本没有持久化对象就无从谈起），这是对"不新增迁移"先例的有意突破。

## 3. 总体思路：四层对象经济

```text
账本层（钱的守恒）      ledger_entries：所有资金流动，from/to 账户，整数分，只追加
    ▲
资产层（有产可持）      assets：house / car / shop，绑定 location，owner 可转移
    ▲
市场层（agent 相互作用） market_listings：挂牌 / 购买 / 撤单，成交价序列完整留存
    ▲
企业层（闭环最后一块）   businesses + employments：work 产生企业收入，工资从企业账户发放
```

账户体系：`agent:<id>`、`business:<id>`、`system:external`（导演注入 / 税收 / 初始注资，显式 reason 入账）。守恒律：任意 tick 内全账户 ledger delta 之和恒为零。

### 3.1 三条"现在就要做对"的设计约束

经济层不是权宜的 v1，而是未来信念系统（认知层 Phase 2）的基座。以下三条事后补代价很高：

1. **市场数据以"可被信念化的形态"存储**：不只存当前挂牌价，ledger 与 listings 保留完整成交价时间序列（谁、何时、什么资产、多少钱）。未来"agent 相信房价会涨"的信念，证据就来自这个序列。
2. **经济事件进入既有 memory 类目**：买房、晋升、被裁员、企业倒闭作为普通事件进入 memory 流（复用 importance / consolidation 链路），让记忆收敛工作（语义记忆、遗忘）自然沉淀出"东边的地涨过三次"这类规律认知——不另建经济记忆系统。
3. **run_quality 从第一天带分布类指标**：工资方差、资产集中度（基尼）、换手率，而不只是个体数值。认知层上线后做 A/B 时，用这些基线证明"信念模型改变了宏观形态"。

### 3.2 与需求层（Phase 1.2）的接口预留

需求层（[MENTAL_STATE_MODEL.md](../engineering/world_design/MENTAL_STATE_MODEL.md) Phase 1.2）为经济行为提供动机（住房需求驱动买房、地位需求驱动买车），经济层为需求提供满足手段。本特性不实现需求层，但 M2 的 `housing_security` 派生化（§4.2）与 M3 的消费闭环（§4.4）按"需求满足 = 经济状态事实"的方向设计，避免需求层落地时返工。**范围评审已于 2026-10-06 完成**（[FEATURE_NEEDS.md](FEATURE_NEEDS.md)）：接口定案为"需求层对经济状态只读调制 + dominant_need 经决策上下文注入，无硬编码映射"；M2 的启动前置改为等需求层 N2（上下文注入）完成。

## 4. 接入设计

### 4.1 账本层（M1，重构多于新增）

新表 `ledger_entries`：

```text
id / run_id / tick_no / created_at
from_account: str        # "agent:<id>" | "business:<id>" | "system:external"
to_account:   str
amount_cents: int        # 恒为正数，方向由 from/to 表达
reason: str              # wage | purchase | living_cost | tax | director_injection | seed_capital ...
ref_type / ref_id: str   # 关联对象：listing / employment / director_event，可空
```

- **金额一律整数分**。`AgentEconomicState.cash`（Float）迁移为 `cash_cents`（Integer），迁移脚本按 `round(cash * 100)` 回填；float 长期累积对不上账是已知脏数据来源。
- `EconomicStateService` 的 `add_cash / update_*` 全部改走转账语义：工资 = `business → agent`，生活费 = `agent → system:external`（M3 起改流向企业，见 §4.4）。
- `AgentEconomicState` 保留为**读投影**（前端与上下文注入继续读它），ledger 是唯一事实源；投影更新与 ledger 写入在同一事务。
- `EconomicEffectLog` 不再新增写入路径（现有 effect 类型保留写入，作为 API `recent_effects` 的兼容投影；新增经济事实一律进 ledger）；其历史数据不回填 ledger（旧 run 标记为 legacy，守恒断言仅对新 run 生效）。
- 每 tick 结算入口仍走 `economic_persistence.persist_tick_economic_state`，纳入 `TickPersistenceCoordinator` 既有事务链；新增守恒断言测试（同事务内 ledger delta 求和为零，违反即回滚）。

### 4.2 资产层与空间锚定（M2）

新表 `assets`：

```text
id / run_id / kind(house|car|shop) / name
owner_agent_id: str | null     # null = 无主（初始挂牌 / 法拍）
location_id: str | null        # 空间锚点：house→住宅 location/plot；car→当前位置；shop→经营场所
attributes: JSON               # kind 专属：car→speed_bonus；house→rooms；shop→business_id
acquired_tick / acquisition_reason
```

双向锚定原则：**每个资产有空间锚点（`asset.location_id`），每个可拥有的空间单元有经济主人**。

- **房子**：`kind=house` 绑定住宅 location（seed 时从 spatial manifest 的住宅 plot 生成，地块有限 → 地价稀缺性天然成立）。购买成功后更新既有的 `Agent.home_location_id` 列（实现修正：该列本就存在，无需 status JSON 间接层，planner / 移动回退链路自动读取），planner 晨间规划以此为出发/回归锚点，movement 通勤距离自动变化。`housing_security` 改为派生值：住在自己拥有（或按期付租，租赁后置）的房产 = 1.0，无房且租金断供 → 衰减。
- **车**：`kind=car`，拥有者生效速度系数 `effective_speed = base_speed × (1 + speed_bonus)`（movement 已是 per-agent speed，接线点为速度解析处）；`location_id` 随主人移动更新，停放位置可供前端渲染（渲染本身未排期，见 §7）。
- 所有权转移 = ledger 记录（钱转卖方）+ `owner_agent_id` 更新 + 事件写入，三者同一 tick 事务，任一失败整体回滚（对齐 `test_tick_effect_rollback.py` 既有约定）。

### 4.3 市场与交易动作（M2）

新表 `market_listings`：

```text
id / run_id / asset_id / seller_agent_id
asking_price_cents / status(open|sold|cancelled)
created_tick / sold_tick / sold_price_cents / buyer_agent_id
```

`SUPPORTED_ACTIONS` 新增三个确定性动作（每个都是显式用例：资格检查 → 规则评估 → 事务执行 → 事件写入）：

| 动作 | payload | 代码侧校验 |
|------|---------|-----------|
| `list_asset` | asset_id, asking_price_cents | 是 owner、无在途挂牌、价格为正整数 |
| `cancel_listing` | listing_id | 是 seller、status=open |
| `buy_listing` | listing_id | status=open、买方非卖方、`cash_cents ≥ asking_price`（原子扣减，防同 tick 双花） |

- 同 tick 多人抢购同一挂牌：按事件顺序串行裁决，先到先得，后者收到 `buy_rejected`（进入情感层 rejected 档位——经济挫折与情绪自动联动）。
- 价格由卖方 LLM 决策自主设定，代码只校验合法性；`market_summary`（在售挂牌 + 近期同类成交价）注入决策上下文（§4.5），价格涌现的最小可行版本即"自主定价 + 观察成交"，不做撮合引擎与拍卖。
- 初始供给的不对称性由 seed 埋入（有人继承店面、海滨地块仅数块）——完全对称的初始条件下分化平庸，见 §8。

### 4.4 企业与雇佣（M3，闭环最后一块）

新表 `businesses` 与 `employments`：

```text
businesses:  id / run_id / name / kind(cafe|shop|farm...) / location_id
             owner_agent_id / account_cents（企业账户，投影自 ledger）
             positions: JSON（职位阶梯，来自 scenario 内容层）
employments: id / run_id / business_id / agent_id / position_id
             wage_cents_per_work / status(active|terminated)
             started_tick / performance: JSON（在岗 tick 数、完成 work activity 数、经手收入）
```

- **工作实物化**：`work` 动作展开为 activity——导航到雇主 business 的 location → 认领功能 zone 的空闲工位（复用 activity 既有 `claimed_resource_id` / `waiting_for_resource` 语义，工位满则排队或改道）→ 持续作业 → 产出计入企业收入（ledger：`system:external → business`，reason=work_output，M4 再演进为库存/销售闭环）。工资随 work 结算从 `business → agent` 发放；企业账户不足 → 欠薪事件（employment 记 arrears，触发情感层 fear/sadness 增量），连续欠薪 → 确定性裁员规则或 owner 决策裁员。
- **职位阶梯放 scenario 内容层**（`economy.yml`，落在 [WORLD_RULE_SYSTEM.md](../engineering/WORLD_RULE_SYSTEM.md) §3.2 规划的内容层）：如 `cafe: [barista(wage=8) → shift_lead(wage=14, 需 30 tick 在岗 + 绩效线) → manager(wage=22, 每店限 1)]`。
- **晋升 = 确定性资格检查 + owner LLM 决策**：代码从 performance（activity 完成记录、经手收入——全是 ledger 与事件流现成数据）判定合格者名单，owner 在日界（搭 `run_evening_reflection` 车，独立事务）从名单选人；决策上下文带 relationship 数据 → 晋升天然携带人情与职场政治。落选事件进 memory 流与情感层。
- **消费闭环（M3 最小版）**：居民每 tick 的生活/食物开销（现有 `FOOD_COST` 费率）改流向其当时所在或最近的营业中 business（`agent → business`，reason=living_cost）；无可达商家时回落 `system:external`。由此"消费 → 企业收入 → 工资 → 消费"闭合，客流用脚投票塑造商业格局。完整库存/商品系统后置（§7）。

### 4.5 决策上下文注入

沿用心智层三层注入模式，成本递增：

1. **零成本自动层**：`AgentEconomicState` 投影（cash、employment）经 `self_status` 既有链路自动可见。
2. **派生摘要层（主要注入点）**：`build_agent_world_context` 新增 `self_economic_state`（现金、资产组合一行摘要、职位与工资、住房状态）与 `market_summary`（在售挂牌 top-N + 近期同类成交价，限一行 + 小结构）。planner / reflector 的基础世界上下文同样带上。
3. **提示词层**：`prompt_loader._render_decision_context_hints` 新增"经济状况与市场"提示段；`system.md` 认知规则加一条：经济决策受资源约束，价格与工资由世界内行为决定。

约束：LLM 输出中的金额/数量一律经代码解析校验（整数、非负、余额覆盖），解析失败按动作被拒处理——**模型永远不做算术的终审**。

### 4.6 前端与 API

- M1：API 零改动起步（economic summary 既有端点透传投影）。
- M2：agent 详情面板新增**资产卡**（房产 / 车辆 / 挂牌中）；新增市场挂牌列表视图（run 级）；`home_location_id` 在世界视图标记。
- M3：agent 详情面板补职位 / 工资 / 绩效；business 视图（owner、雇员、账户余额、职位空缺）——同时消化 BACKLOG 既有 P1"agent economic summary 进入详情页"与部分"治理/经济运营视图"欠账。
- 舞台视觉（门口像素小车、招聘告示、房产名牌）明确未排期（§7）：M2/M3 只做数据层展示，叙事级呈现等经济跑稳后按像素精灵升级同一路径处理。

### 4.7 评估

`backend/app/evaluation/run_quality.py` 新增 `economy` 指标组：

- **分布类**（§3.1 约束 3）：现金 + 资产估值的基尼系数、工资方差、资产集中度（top-1 持有占比）。
- **活性类**：资产换手率（成交数 / 资产总数）、货币流通速度（ledger 总额 / 货币存量）、外部净注入率（system 账户占比，衡量闭环程度）。
- **传导类**：因果链长度——一次外生冲击（导演注入 / 企业倒闭）引发的连续状态变更跨几个 agent、几个系统、持续几个 tick。对照基线：二阶涌现链长通常 3–5 步衰减；稳定 8 步以上即为超预期的深度信号。

基线对照方法复刻 [MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md)：同 seed 开关经济，每档 ≥2 组，重点看动作熵、换手率、工资方差是否"活着"（三项全平 = 世界太均衡，需加扰动，见 §8）。

## 5. 分阶段交付

| 阶段 | 内容 | 行为变化 |
|------|------|----------|
| M1 账本 | `ledger_entries` + cash→整数分迁移 + `EconomicStateService` 转账语义重构 + 守恒断言测试 | 玩法不变；钱的流动可审计、可回放 |
| M2 资产与市场 | `assets` + `market_listings` + `list/cancel/buy` 动作 + home 锚点 + 车速度系数 + `housing_security` 派生化 + 市场摘要注入 + 前端资产卡（后端已落地 2026-10-06；前端资产卡/市场视图随后补） | 最小涌现单元："有人买了房 / 买了车"成为可观察事实 |
| M3 企业与雇佣 | `businesses` + `employments` + work activity 接企业账户 + 工资闭环 + 消费改流 + 职位阶梯与日界晋升 + business 视图 | 经济闭环成型：破产 / 失业 / 晋升 / 职场政治成为可能 |
| M4 指标与调优 | run_quality 经济指标组 + 导演经济事件（税收 / 补贴 / 利率）+ 对照 run 与调参 | 从"能交易"到"有宏观现象"，且可度量 |

顺序逻辑：**先让"钱在哪里挣"变实（M1），再让"钱花在哪"变实（M2），然后让"怎么挣更多"变实（M3），最后让宏观可度量、可干预（M4）**。每阶段结束都有可观察的新现象，不需要等全链路完成才验证方向。

准入约束（沿用 roadmap 执行节奏与 P0 纪律）：

- 先写失败测试再实现；每阶段的新增写入路径以事务回归测试为准入条件（对齐 `test_tick_effect_rollback.py` 约定：ledger 写失败 ⇒ 同事务 events / assets / employments 一起回滚）。
- 不新增独立 commit 点：经济写入只 flush，commit 归属 tick 事务（inline）或写事务（isolated）；日界晋升 / 裁员走日界自己的独立事务，严禁并入 tick 事务。
- 不碰内存态陷阱：直接改 ORM 行 + flush，不经 `WorldState.AgentState.status`（易失）。
- 每个新动作必须有 heuristic 后端可跑的确定性路径（资格 / 校验 / 结算全在代码侧），LLM 仅影响意图选择。
- 能力门控：scenario yml `capabilities.economy`（参照 `mental_state` 的 runtime_config 机制，默认开启）；旧 run 无 ledger 数据时经济视图显示空态，不做回填。
- 提交粒度建议：`feat(sim): add ledger with transfer semantics`、`feat(sim): add asset ownership and market listings`、`feat(sim): close wage loop through business accounts`、`feat(frontend): add asset card and market view`。

规模预估（以心智层 Phase 8 实测 ~2,100 行为基准）：合计约 4,500–6,500 行（测试占 45–50%），M1 ≈ 700–1,000（后端）、M2 ≈ 1,600–2,500（后端 + 前端）、M3 ≈ 1,700–2,500、M4 ≈ 800–1,200。M3 触碰面最广（activity / day_boundary / seed / planner），是排期风险最高的阶段。

## 6. 验收场景

```gherkin
Feature: 对象经济系统

  Scenario: 账本守恒与原子回滚
    Given 一个正在执行的 tick，内含工资发放与资产购买
    When 任一 ledger 写入失败
    Then 同事务的 assets / listings / employments / events 全部回滚，无半更新痕迹
    And 正常提交的 tick 满足：全账户 ledger delta 之和为零（system 账户显式入账除外）

  Scenario: 买房改变生活锚点
    Given Alice 挂牌出售她的海滨房，Bob 现金充足
    When Bob 的 buy_listing 被裁决通过并随 tick 事务提交
    Then 钱转入 Alice 账户、房 owner 变为 Bob、事件写入 timeline，三者在同一事务
    And Bob 的 home_location_id 更新，下一日晨间规划从新房出发，通勤距离可观测变化

  Scenario: 同 tick 抢购先到先得
    Given 两个 agent 在同一 tick 对同一挂牌发出 buy_listing
    When 按事件顺序串行裁决
    Then 先到者成交，后到者收到 buy_rejected 且现金未扣
    And 后到者的情感层呈现 rejected 档位反应

  Scenario: 车提升移动能力
    Given Bob 拥有一辆 speed_bonus=2.0 的车
    When Bob 发起跨镇移动
    Then 其 effective_speed 为步行基线的 3 倍，到达 tick 相应提前

  Scenario: 工资闭环与欠薪传导
    Given 咖啡馆企业账户余额不足以支付本 tick 工资
    When work 结算执行
    Then 产生欠薪事件而非负余额，employment 记录 arrears
    And 雇员情感层出现 fear/sadness 增量，事件进入 memory 流

  Scenario: 晋升是资格 + 决策两段式
    Given shift_lead 有空缺，两名雇员满足在岗时长与绩效线
    When 日界 owner 决策执行
    Then 合格名单由代码判定，owner 仅从名单中选择
    And 落选者的落选事件进入 memory 流，relationship 数据可观测变化

  Scenario: 确定性（heuristic 后端）
    Given heuristic 后端与同一事件流
    When 执行两个相同 run
    Then ledger / assets / employments 状态完全一致

  Scenario: 宏观指标可评估
    Given 一个跑满对照时长的 economy-on run
    When 运行 run_quality 评估 CLI
    Then 输出基尼系数、工资方差、换手率、因果链长度指标
    And 与 economy-off 基线 run 的差异可解释
```

## 7. 兼容边界

- **不做**：创业注册（用存款开新 business，M4 后迭代）、信贷 / 抵押 / 银行、租赁市场（付租住房后置）、库存 / 商品系统（M3 用消费改流近似闭环）、拍卖与撮合引擎、跨 run 经济延续、通胀建模。
- **不做舞台视觉呈现**：资产归属的舞台渲染（停车、告示、名牌）进未排期候选，与像素精灵升级同批处理。
- 旧 run / economy-off scenario：经济视图空态，scalar 投影维持现有语义，无 ledger 守恒断言。
- `EconomicEffectLog` 只读保留，不迁移历史数据。
- 职位阶梯、初始资产分配、地块稀缺度全部是 scenario 内容层资产（yml），平台代码不含任何具体世界的经济参数。
- 与治理 / 导演的边界：经济违规（欺诈、偷窃）暂不进治理案件体系；导演经济工具（税 / 补贴）M4 才有，此前导演无法干预经济。

## 8. 风险与对策

| 风险 | 对策 |
|------|------|
| LLM 做算术出错（报价 / 余额判断） | 金额一律代码侧解析校验，模型只出意图；校验失败按动作被拒处理并给 rejected 反馈 |
| float 漂移导致账对不上 | M1 即切整数分，迁移一次到位；守恒断言进事务回归测试 |
| 初始条件对称 → 分化平庸 | seed 故意埋不对称：继承店面、稀缺海滨地块、技能差异；对照 run 检查动作熵 / 换手率 / 工资方差，三项全平即加扰动 |
| LLM 决策"太乖"，市场一潭死水 | 扰动源已在手中：情感层波动、需求层匮乏压力（Phase 1.2）、导演注入冲击；评估指标监控均衡化倾向 |
| 闭环失控（集体破产 / 财富极端集中） | M4 导演稳定器（补贴 / 税收）；宏观不稳定本身是产品玩法而非 bug，但需 run_quality 告警线 |
| 多系统耦合调参组合爆炸（经济 × 心智 × 需求 × 记忆） | 每层独立 `capabilities` 门控可关；严格分阶段准入；每参数变更跑对照而非单点观察 |
| 涌现是"LLM 配合演出"而非真实信念驱动 | ledger 与事件流提供行为-资金一致性证据（是否有人逆势操作且正确）；三阶涌现（泡沫 / 挤兑）明确留给认知层，本阶段验收只认二阶链 |
| M3 触碰面最广，排期风险最高 | M3 前先完成需求层范围评审（roadmap P1），消费闭环按最小版（费率改流）落地，库存 / 商品系统不进本特性 |
| 经济事件撑爆 memory 流 | 复用 importance / consolidation 既有链路，例行交易（日常消费）低 importance，仅产权 / 雇佣 / 倒闭级别事件高 importance |

## 9. 参考资料

- 世界规则总纲：[engineering/WORLD_RULE_SYSTEM.md](../engineering/WORLD_RULE_SYSTEM.md)（内容层 / 机制层拆分，经济对象是其第一个实际用户）
- 落地范式先例：[FEATURE_MENTAL_STATE.md](FEATURE_MENTAL_STATE.md)（结构化状态 + tick 事务 + 上下文注入 + run_quality 四件套）；`backend/app/scenario/bundle_world/state.py`（apply/persist 拆分）、`backend/app/sim/tick_persistence_coordinator.py`（事务链）
- 现有经济实现：`backend/app/sim/economic_state_service.py`、`backend/app/sim/economic_persistence.py`、`backend/app/store/repository_modules/economic.py`
- 空间与动作接线点：`backend/app/sim/action_resolver.py`（SUPPORTED_ACTIONS）、`backend/app/sim/activity.py`（资源占用）、`backend/app/sim/movement.py`（per-agent speed）、`backend/app/scenario/spatial_manifest.py`（zone / plot）
- 日界流程：`backend/app/sim/day_boundary.py`（晋升 / 裁员决策挂载点）
- 需求层设计：[engineering/world_design/MENTAL_STATE_MODEL.md](../engineering/world_design/MENTAL_STATE_MODEL.md)（Phase 1.2，经济动机侧）
- 评估方法：[operations/MENTAL_STATE_BASELINE_RUN.md](../operations/MENTAL_STATE_BASELINE_RUN.md)（基线对照方法）、[operations/RUN_QUALITY.md](../operations/RUN_QUALITY.md)
- 相关待办：[BACKLOG.md](BACKLOG.md)"对象经济系统"条目；[engineering/roadmap.md](../engineering/roadmap.md) Phase 9
