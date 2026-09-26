# Jev 决策后端与分层认知

状态：设计稿（未实现）。

## 1. 目标

把"每个居民每个 tick 一次完整 LLM 调用"的 reactor 成本结构，换成"高频廉价决策 + 低频生成"的分层结构：

1. 引入 Jev（TypeSafe AI 的 System One 决策模型）作为第四个 cognition backend，承接 reactor 的高频动作决策。
2. 生成性工作（对话台词、每日计划、每日反思）继续走 claude_sdk / langgraph，不迁移。
3. 引入置信度路由：Jev 高置信决策直接执行，低置信升级给 LLM，确定性兜底仍是 heuristic。
4. 顺带提升两个"硬编码规则打分"环节的质量：导演观察者的怀疑/连续性判断（试点），以及后续的记忆 importance / emotional_valence 打分。

量化目标（M3 验收时校准）：

- 8 居民 × 8 小时 run 的 reactor 决策成本降到 $1 以内。
- reactor 决策 P50 延迟降到 500ms 内。
- 行为质量（run_quality 的 action-type entropy）不低于 heuristic，相对 claude_sdk 基线下降不超过 15%。

## 2. 背景：Jev 是什么

TypeSafe AI 于 2026-09-15 发布的 System One 模型。不是 LLM，不生成文本：输入一段 `state`（文本/JSON）加一组类型化问题，返回校准过的类型化决策（概率 + 置信度）。命名来自 Kahneman 的快思考（System One）与经济学家 Jevons。

| 维度 | 要点 |
|------|------|
| 三种原语 | Choice（≤255 选项，返回每项概率）；Score（按有序 rubric 打 2–10 级）；Noul（陈述真值概率 0–1）。单次请求可并行携带多个问题，问题之间互相隔离 |
| 延迟/成本 | 70–500ms 端到端；输入 $0.042 / 1M tokens，输出免费 |
| 访问 | API-only，`POST /v1/systemone`（非 OpenAI 兼容），官方 Python/TS SDK；也可经 OpenRouter。社区有开源自托管复刻 Open-Jev（Qwen3.5 底座），提供同形端点 |
| 限速 | 1,200 请求/分钟（≈ 20 请求/秒），单请求 64k tokens |
| 弱点 | 中文准确率下降；计数/算术/日期比较不可靠；大而杂的 state 有 context rot；无提示注入抗性；不能生成文本 |

> 以上规格来自 2026-09 官方文档与公告，官方速度/成本对比为自报数据，第三方复测（jev-arena）显示约 4 倍快/便宜、准确率略逊于同档 LLM。实现与验收以我们自己的 run 数据为准。

与现有认知架构的对应关系是本设计的核心依据：`reactor`（每 tick 快决策）对应 System 1，`planner` / `reflector`（日界慢思考）与台词生成对应 System 2。Jev 只承接前者。

## 3. 总体思路：三层认知

```text
heuristic   确定性兜底：无外部依赖，测试与降级默认
    │
jev         System One：高频、廉价、类型化决策（Choice / Score / Noul）
    │ 低置信（confidence < 阈值）时升级
claude_sdk / langgraph   System Two：对话台词、每日计划、每日反思
```

- 默认 backend 不变（claude_sdk），`jev` 通过 `TRUMANWORLD_AGENT_BACKEND=jev` 显式启用。
- Jev 任何失败（网络、限速、解析）回落到与 claude_sdk 相同的 fallback intent 链路，世界不中断。
- Jev 不出现在前端；`AgentDecisionResult` / `DirectorAssessment` 结构不变，前端零改动。

## 4. 接入设计

### 4.1 新增 cognition backend：`jev`

新增包 `backend/app/cognition/jev/`：

- `client.py`：`TypeSafeClient`，httpx 直连 `/v1/systemone`（不引入 SDK 依赖，便于替换为 Open-Jev 自托管端点），`Authorization: Bearer $TYPESAFE_API_KEY`，429 按 retry-after 退避重试。
- `questions.py`：Choice / Score / Noul 问题构造器（criteria 显式、字面化措辞——Jev 按字面理解指令）。
- `state_serializer.py`：从 `invocation.context` 序列化**英文**紧凑 state（见 4.4）。
- `agent_backend.py`：`JevAgentBackend`，实现 `AgentCognitionBackend` 协议（[interfaces.py](../engineering/AGENT_BACKEND_ABSTRACTION.md)）；`plan_day` / `reflect_day` 返回 `None`（与 heuristic 一致，日界任务继续由 director backend / claude 链路承担）。

接线点：

- `cognition/registry.py` 的 `build_agent_backend()` 增加 `jev` 分支。
- `infra/settings.py`：`agent_backend` Literal 增加 `"jev"`；新增 `TRUMANWORLD_JEV_API_KEY`、`TRUMANWORLD_JEV_BASE_URL`（默认官方端点）、`TRUMANWORLD_JEV_MODEL`（默认 `jev-latest`）。
- 未配置 API key 时 fail fast，报错方式对齐 claude CLI 缺失的 `UpstreamApiUnavailableError`。

### 4.2 决策问题映射

一个居民一个 tick 的全部判断打包进**一次**请求（问题并行且隔离，加问题几乎不加延迟）：

| 判断 | 原语 | 候选/标尺来源 |
|------|------|------|
| 下一步动作（move/talk/work/rest） | Choice | `invocation.allowed_actions`，criteria 取场景 activities 定义 |
| 移动目的地 | Choice | 当前开放地点 |
| 交谈对象（仅当选中 talk） | Choice | 同地点在场居民 |
| mood / energy 更新 | Score | 2–10 级 rubric |
| 是否继续当前对话、是否响应他人搭话 | Noul | — |

映射到 `AgentDecisionResult`：Choice 结果填 `action_type` / `target_*`，Score 结果进 `payload`（供 mental_state 后续消费），低置信度也进 `payload`（供 M4 路由）。

**台词策略（talk 的 `message`）**：Jev 决定"做什么、对谁说"，台词属于生成性工作。conversation_scheduler 已限制每会话 6 turns，talk 是低频动作，台词单独走一次轻量 LLM 调用；M3 初期可先用现有模板台词过渡。

### 4.3 试点 A：导演观察者语义评估（先落地、先验证）

现状（`backend/app/director/observer.py`）：`continuity_score` 是 `rejected * 0.18 + director * 0.22` 的硬编码权重，怀疑分级是硬编码阈值。新增 Jev 辅助评估：

- state：近 N 个事件的英文摘要 + 主体（Truman）状态快照。
- questions：Noul（"最近事件会提升主体对世界虚构性质的怀疑"）、Score（连续性风险 rubric）、Choice（最需要导演关注的 focus agent，≤3）。
- 开关 `TRUMANWORLD_DIRECTOR_OBSERVER_JEV_ENABLED`，默认关；Jev 失败/超时回落现有规则版。
- 每 tick 一次调用（低频、只读、可回落），是验证模型质量的最小风险试点。

### 4.4 主线 B：reactor 动作决策

`JevAgentBackend.decide_action(invocation)`：

1. `state_serializer` 从 `invocation.context` 序列化英文紧凑 state（身份、位置、时间、工作记忆摘要、在场者、近期事件、活跃指令）。不复用现有中文 prompt——Jev 英文准确率更高，且 state 需要的是结构化字段而非行文。
2. `questions` 按 4.2 构造。
3. 结果映射为 `AgentDecisionResult`；action 不在 `allowed_actions` 内、解析失败或置信度异常时按调用失败处理，走 orchestrator 现有 fallback intent 链路。

State 预算控制在 2–4k tokens：只放与本居民相关的字段，防 context rot。注意本地端点存在更紧的截断预算（见 §8.3），`state_serializer` 必须把身份、计划、活跃指令等关键字段放在最前，因为截断保留开头、丢弃结尾。

### 4.5 置信度路由（M4）

- `TRUMANWORLD_JEV_MIN_CONFIDENCE`（默认 0.6）：低于阈值的决策升级给 claude_sdk reactor，路由比例写入遥测。
- 限速错峰：1,200 req/min ≈ 20 居民决策/秒。1s tick 下居民数 ≤ 20 无需处理；超过后按 tick 分片决策（其余居民沿用惯性/兜底动作）——这本身符合世界观：不是所有居民每秒都重新决策。

### 4.6 遥测与评估

- 复用 `LlmCall` 链路（`sim/llm_call_collector.py` → `llm_call_writer.py`）：`model=jev-1.13.0`，input/output tokens 与 latency 直接取自响应 `usage`，cost 按 jev 单价计算（input $0.042/1M，output 免费）。`truman world cost` 无需改动即可对比 backend。
- A/B：同场景、同 seed 各跑一组 `heuristic` / `jev` / `claude_sdk`，用 run_quality（action-type entropy、rejection rate、subject alert）+ LlmCall 成本出对照表。

## 5. 分阶段交付

| 阶段 | 内容 | 行为变化 |
|------|------|------|
| M1 基础设施 | `cognition/jev/` client + questions + registry/settings 接线 + `.env.example`，client 用 fake transport 单测 | 无（默认 backend 不变） |
| M2 试点 A | 导演观察者 Jev 评估：env 开关、规则版回落、分歧率对照脚本 | 仅 env 显式开启时 |
| M3 主线 B | `JevAgentBackend` reactor + 台词策略 + A/B run 验收 | 仅 env 显式开启时 |
| M4 路由 | 置信度路由混合后端 + 居民分片错峰 | 混合模式可选 |

准入约束：

- 本特性不新增持久化写入路径——决策层只读，写入仍走既有 tick persistence 事务，不触发 roadmap P0 事务回归门槛。
- 每个新增外部调用都必须有失败回落测试（Jev 异常 → 规则版/fallback intent）。
- 遵守产品约束：Jev 只做选择与打分，不生成居民心理文本；导演注入事件的 payload 进入 state 前需过滤（Jev 无注入抗性，state 内容应来自受控世界事件，用户自由文本需长度与格式限制）。

## 6. 验收场景

```gherkin
Feature: Jev 决策后端

  Scenario: 未配置 key 时快速失败
    Given TRUMANWORLD_AGENT_BACKEND=jev 且未配置 TRUMANWORLD_JEV_API_KEY
    When 构建 agent backend
    Then 报 UpstreamApiUnavailableError，错误信息包含配置项名称

  Scenario: 观察者评估回落规则版
    Given 导演观察者 Jev 评估已开启
    When Jev 调用超时或返回不可解析结果
    Then DirectorAssessment 与现有规则版输出结构一致
    And 世界 tick 不中断

  Scenario: reactor 决策限定在候选动作内
    Given 居民 Alice 的 allowed_actions 为 move/talk/work/rest
    When Jev 返回 choice
    Then AgentDecisionResult.action_type ∈ allowed_actions
    And 越界 choice 按调用失败处理并走 fallback intent

  Scenario: 台词仍由生成式后端产生
    Given Jev 决策为 talk 并选定对象 Bob
    Then 台词 message 来自 LLM 单独调用或模板，而非 Jev 响应

  Scenario: 成本可观测
    Given 一个 run 使用 jev backend 完成
    When 查询 truman world cost
    Then LlmCall 记录含 jev 模型名、input/output tokens 与 latency
    And cost 按官方单价计算

  Scenario: A/B 行为质量门槛
    Given 同场景同 seed 的 heuristic / jev / claude_sdk 三个 run
    Then jev 的 action-type entropy 不低于 heuristic
    And 相对 claude_sdk 基线下降不超过 15%
```

## 7. 兼容边界

- `heuristic` 仍是无外部依赖环境（测试/CI）的默认 backend；jev 需显式启用。
- `plan_day` / `reflect_day` / 对话台词 / 导演干预提案不迁移到 Jev。
- `AgentDecisionResult`、`DirectorAssessment`、事件与 API 契约不变，前端零改动。
- 官方 API 与本地端点（laya / kev 等）共用同一 client 抽象，切换只改 `TRUMANWORLD_JEV_BASE_URL`（本地部署见 §8 与 [engineering 对应 runbook](../operations/JEV_LOCAL_DEPLOYMENT.md)）。

## 8. 本地 / 自托管选型与实测（2026-09-26）

### 8.1 开源生态结论

HF 上约 240 个 "jev" 结果中约 70–90 个是真实项目，分四条路线：decoder 复刻（LoRA + 决策头）、encoder、无训练 adapter、GGUF/llama.cpp。质量参照以 Benchmark Heaven 的 JevBench v1.4.2（独立、封闭题集）为准：decider-4b 64.1 第 1、官方 Jev 63.3 第 2、JevK5 62.0 第 3；Open-Jev（ZefanCai）公开子集 85.28% 但封闭子集掉到 29.9%，总分垫底——模型卡自报数字普遍是公开 231 题子集，互相不可比。

| 候选 | 规格/许可 | serving | 评估 |
|------|-----------|---------|------|
| **laya**（Convai Innovations） | 0.4B encoder，Apache-2.0，PyPI 正式包 | 自带 `laya[serve]`，官方 Jev 线协议 | 本机首选：CPU 友好、8k 名义上下文；但基线 checkpoint 零样本质量有限、english 实际 max_len=512 |
| **kev**（jaredpalmer） | 0.8B–27B，Apache-2.0 | `python -m kev.serve`，TypeSafe SDK 兼容 | GPU 机器上的首选 A/B 对象，自报精度最接近 Jev |
| **JevK5** | 4B/9B/2B，Apache-2.0 | allebee/jevk5，H100 ~13ms | JevBench 独立榜单第 3，需 GPU |
| **Open-Jev**（ZefanCai） | 2B/9B/27B，MIT+Apache-2.0 | 自研 server（全局锁串行） | 参考实现 + CC0 训练数据源；sealed 泛化差，不作生产 serving |
| **openjev** 27B | vLLM/MLX，性能最好 | 自带 server | **CC-BY-NC-4.0 禁商用**，排除 |
| **Jev-Style** GGUF | 0.8B–2B，Apache-2.0 | llama.cpp / LM Studio | 消费级 GPU / llama.cpp 生态时再看 |

### 8.2 本机实测（36 核 Xeon E5-2686 v4，314GB 内存，无可用 GPU）

选定 laya 0.3.20 实测，HTTP server（`/v1/systemone`），载荷为 §4.2 的 5 问题 / 19 criteria 形态：

| 场景 | 实测结果 |
|------|----------|
| english checkpoint（max_len=512），顺序 | HTTP P50 ≈ 3.0–3.2s，input_tokens 2560 |
| typed-decisions checkpoint（max_len=1024） | ≈ 6.6s |
| english + `max_len=2048` 不截断 | 17.9s（CPU 前向吞吐 ≈ 525 token/s） |
| 并发（server 串行锁） | 吞吐上限 ≈ 0.33 req/s；8 居民单 tick 突发 22.9s；2 并发 5.8s |
| 并行实测（batch / 进程内多线程 / 4 进程多端口） | 分别 0.89x / 1.35x / ≈1.6x（0.56 req/s）——CPU 内存带宽瓶颈，堆并行无效，吞吐只能靠 GPU |
| torch 线程 | 36 最优；72 线程反而降到 5.3s（过度订阅） |

### 8.3 对本设计的直接影响

1. **state 预算分歧**：设计 state 2–4k token，但 laya english checkpoint 每序列 max_len=512（typed-decisions 1024），超长部分被右侧静默截断（保留开头）。本地 profile 下 state 压缩到 ~400 token，且关键字段前置。
2. **角色分工修正**：本机 laya 定位 = M2 试点（低频、异步、可容忍 3–6s 延迟）+ 开发调试（手动 step）。M3 reactor 全速 tick 必须走官方 API 或 GPU 机器；本地端点是协议/链路验证，不是质量或性能基线。
3. **置信度校准警示**：english checkpoint 自带温度参数越界，运行时警告 confidence 未校准——本地端点的 confidence 不可用于 M4 置信度路由调参。
4. **协议差异（实测观察）**：响应较官方多出 `answer_confidence` / `action` / `legend` / `routing` 字段，`usage.output_tokens` 恒为 0，noul 无 probabilities；`model: "jev-latest"` 被映射为自动路由。client 宽松解析即可（与 §4.6 一致）。
5. 部署与复现步骤见 [operations/JEV_LOCAL_DEPLOYMENT.md](../operations/JEV_LOCAL_DEPLOYMENT.md)。

### 8.4 何时再看其他候选

- kev 9B / JevK5：拿到 GPU 机器后作为本地 A/B 首选（质量与官方最接近、正经 serving）。
- Open-Jev（ZefanCai）：继续作为参考实现与 CC0 训练数据来源（若未来想自训小决策头）。
- Jev-Style GGUF / JEV-CPU：需要 llama.cpp 生态或零 GPU 环境时。

## 9. 风险与对策

| 风险 | 对策 |
|------|------|
| 官方评测自报、第三方复测准确率略逊 | 先 M2/M3 用自己的 run 验证；输入单价极低，试错成本近零 |
| 中文准确率下降 | state 序列化统一英文 |
| 无注入抗性 | state 只含受控世界数据；导演注入 payload 过滤（长度/格式白名单） |
| 计数/算术/日期不可靠 | 世界规则、经济、时间判断全部留在代码（现状已如此，不依赖模型） |
| 限速 1,200 req/min | 每居民每 tick 一请求（问题打包）；>20 居民分片错峰（M4） |
| 供应商锁定 | client 抽象 + 本地同形端点兜底（laya 已实测可用，见 §8） |
| context rot | state 2–4k tokens 预算，只放相关字段 |

## 10. 后续候选（暂不排期）

- 记忆 `importance` / `emotional_valence` / `belief_confidence` 批量打分（配合 BACKLOG 记忆系统收敛）。
- run_quality 离线批量事件分类与打分（map-reduce 场景）。
- kev / JevK5 在 GPU 环境的本地 A/B 评估（拿到 GPU 机器后）。

## 11. 参考资料

- 官方：<https://typesafe.ai>、<https://docs.typesafe.ai/introduction>、发布公告（2026-09-15）
- Python SDK：<https://github.com/typesafe-ai/typesafe-sdk-python>
- 本地实现：laya <https://pypi.org/project/laya/>（本机实测选定）；Open-Jev <https://github.com/Zefan-Cai/Open-Jev>；kev <https://github.com/jaredpalmer/kev>；JevK5 runtime <https://github.com/allebee/jevk5>
- 独立评测：JevBench（Benchmark Heaven）<https://benchmarkheaven.com/jev-models>（注意另有同名 Jevify / kishida 基准，数字不可比）
- 内部：[engineering/AGENT_BACKEND_ABSTRACTION.md](../engineering/AGENT_BACKEND_ABSTRACTION.md)、[engineering/CURRENT_ARCHITECTURE.md](../engineering/CURRENT_ARCHITECTURE.md)、[engineering/roadmap.md](../engineering/roadmap.md) Phase 7、[operations/JEV_LOCAL_DEPLOYMENT.md](../operations/JEV_LOCAL_DEPLOYMENT.md)、`backend/app/director/observer.py`
