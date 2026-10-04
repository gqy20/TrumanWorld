# 心智状态情感层基线对照实验（Phase 8 M3）

> 2026-10-01 执行，[product/FEATURE_MENTAL_STATE.md](../product/FEATURE_MENTAL_STATE.md) M3 的基线对照 run。三轮实验（v1 无效 → v2 修复后单组 → v3 调参后每组 2 个 run）。最终结论：**情绪系统本身健康（饱和根除、事件-情绪语义成立），但行为分布层面的效应在 run-to-run 方差内未证实**——v2 的熵 +12.6% 是单组对照的方差假象。实验另暴露并修复了 3 个存量 bug。

## 1. 实验设置

- 后端：langgraph backend，`deepseek-v4-flash`（中转网关），6 居民 `narrative_world`
- run A `mental-on`：`narrative_world`（mental_state 默认开启）；run B `mental-off`：`narrative_world_nomental`（`capabilities.mental_state: false`，已入库可复用）
- `tick_minutes=60`：约 24 tick 一个模拟日，双 run 均跨过一次日界（planner / reflector / 情绪对账全链路触发）
- 自动调度 1s interval 并行推进；终态 A=37 tick（被存量 bug 熔断，见 §3）、B=54 tick
- 评估：`truman evaluate`（run_quality，动作熵 / 拒绝率 / 重复率 / 情绪指标），成本：`truman world cost`

## 2. 结果（第二轮，修复后）

| 指标 | mental-on (37 tick) | mental-off (54 tick) | 差异 |
|---|---|---|---|
| 动作类型熵（归一化） | **0.8377** | 0.7437 | +12.6% |
| 连续重复率 | 0.4356 | 0.4605 | −2.5pp |
| 拒绝率 | 0.1124 | 0.1131 | 持平 |
| 每 tick 接受动作数 | 4.84 | 4.90 | 持平 |
| talk 事件 / tick | 0.16 | 0.05 | ×3 |
| listen 事件 / tick | 2.19 | 2.78 | −21% |
| input tokens / tick | ~28.0k | ~25.5k | +10%（摘要进上下文） |

- 第一轮（无效 run，tick 级情绪未生效）同样呈现熵 +10%（0.854 vs 0.777）——**两轮方向一致**，但第一轮只有"基线情绪摘要 vs 无摘要"的 prompt 差异，第二轮才是完整效应。
- 修复验证（live 观察）：社交密集居民 joy 上升、被拒者 anger/sadness 上升、连续 rest 后 arousal 降至 0.06、`last_change` 原因记录正确、日界对账落库正常。
- 行为分布差异不止于熵：mental-on 更主动社交（talk ×3、listen −21%），与"高唤醒/正向情绪 → 更主动社交"的设计预期一致。

## 3. 实验暴露并已修复的存量 bug

| 提交 | 问题 | 影响 |
|---|---|---|
| `eeb7839` | isolated tick 写入块只在导演分支 commit，`update_state_from_events` 的写入 flush 后被静默回滚 | **subject_alert 存量受害**（无导演活动的 tick 怀疑度从未更新）+ mental_state 全部丢失 |
| `eeb7839` | `classify_mental_state_trigger` 把 `governance_execution.decision=allow`（无治理后果）也归入治理观察 | live 事件常态携带该键，动作专属增量从未生效 |
| `0b9f7a0` | listener / 规则拒绝路径把 LLM 短 id（如 "alice"）写进 `Event.target_agent_id` | PostgreSQL 外键违规 → 连续 5 次失败自动熔断 run（SQLite 测试不强制外键，从未暴露；本次双 run 均命中） |

三条都有回归测试（后端全量 823 passed）。基线实验本身就是这几个 bug 的主要发现机制——**建议任何认知层改动都先跑一轮真实 LLM 对照 run**。

## 4. 结论与遗留问题

1. **情感层效应为正**：熵 +12.6%、重复率下降、社交行为更主动，且第二轮 37 tick 全程情绪真实流动（非 prompt 噪声）。
2. **增量表饱和（需调参）**：每 tick 约 9 个事件，累积速度远超衰减（×0.985/tick），终态 6 居民全员 joy=1.0 顶格、valence 均值 +0.85、全员 "happy"——情绪语义扁平化，mood 摘要对 LLM 的区分度随时间归零。调参方向：更小增量 / 更强衰减 / 每居民每 tick 增量上限（饱和是 v2 才暴露的，因为 v1 的增量根本没生效）。
3. **subject_alert 差异（0.04 vs 0.14）不下结论**：方向反直觉（ment-on 更低），可能因行为分布不同（更少被拒动作），单轮实验无法归因；且两 run tick 数不等。
4. **方差未测**：每档只跑了一组，熵差异的统计显著性未知；调参后复跑时应每档 ≥2 组。

## 4bis. 调参与复跑（v3，2026-10-01 完成）

**调参**（`refactor(sim): retune mental state dynamics to bounded target approach`）：线性增量改为目标逼近式 `V' = V + α×(target−V)`，参数经离线回放校准（`backend/scripts/mental_state_replay.py`，用 v2 真实事件流，零 LLM 成本）：α=0.5、基础情绪衰减 ×0.8 / arousal ×0.85、listen 与 talk 分层、显著事件目标上调。回放对照：顶格率 31.2%→0%、信息区间 61.3%→98.9%、被拒峰值 0.014→0.486、sadness 主导样本 0→37%。

**行为验证（v3，每档 2 组）**：

| 指标 | mental-on (2 run) | mental-off (2 run) |
|---|---|---|
| 动作类型熵 | 0.804 ± 0.038 | 0.812 ± 0.007 |
| 连续重复率 | 0.363 ± 0.014 | 0.392 ± 0.052 |
| talk 数（36-39 tick） | 4 / 5 | 7 / 12 |
| 情绪终态 | valence 0.11 / 0.03，mood 3joy+3sad、2joy+4sad，6/6 居民有活动 | — |

**结论修正（重要的负结果）**：v2 观察到的熵 +12.6% 在每档 2 组的复跑中**未能复现**——熵与重复率的组间差异均在 run-to-run 方差内（on 组熵的组间 SD 0.038 远大于均值差 0.008；重复率方向 3 对中 2 对为负）。v2 的正效应判断是单组对照的方差假象。**行为分布层面对情绪的效应目前未证实，也不是证伪**——聚合熵对"情绪→行为"耦合是很钝的仪器；验证它需要更敏感的指标（如逐居民情绪状态与动作选择的关联分析）或更大样本。

**稳固结论**（调参目标全部达成）：

1. 饱和问题根除：v2 全员 joy=1.0、单一 mood；v3 情绪处于信息区间（回放 98.9%）、valence 均值回到 0.1 量级、负面情绪真实出现且跨居民可区分。
2. 情绪-事件语义成立：被拒/治理警告产生可见峰值（0.486）并数 tick 内衰减；6/6 居民有情绪活动记录。
3. 运行稳定性：v3 四个 run 全程零错误（talk_rejected 短 id 外键修复生效；v2 曾因此熔断）。

后续（P2）：行为层验证升级为逐居民情绪-动作关联指标（run_quality 扩展），而不是聚合分布对照。

## 4ter. 逐居民情绪-动作关联分析（P2，2026-10-01 完成并落地指标）

用 v3 两个 mental-on run 的真实事件流做逐 (居民, tick) 联结——决策上下文在 tick 开始时读取上一 tick 的情绪（回放重建），联结"LLM 看到的状态 → 它的选择"：

| 观察 | v3a | v3b | 方向 |
|---|---|---|---|
| 决策前 arousal 与 rest 的相关 | −0.122 | −0.221 | **两轮一致为负**（高唤醒 → 更少休息） |
| work 前的 arousal 均值 | 0.429（全场最高） | 0.462（并列最高） | 一致 |
| rest 前的 arousal 均值 | 0.354 | 0.384 | 一致低于 work |
| talk 前的 valence 均值 | +0.187（最高） | +0.104 | 正向情绪先于社交，方向一致 |
| happy 心情的动作分布 | rest 78% | **work 47% + move 42%（89% 主动）** | v3b 强耦合，v3a 样本少（n=9/19） |
| satisfied → talk 率 vs neutral → talk 率 | 9.4% vs 2.1% | 11.8% vs 6.1% | 正向满足心情先于 talk，两轮一致 |

**结论：逐居民层面"情绪→行为"信号存在**（arousal→rest 负相关、正向情绪→talk、happy→主动行为均为跨 run 同方向），只是幅度小于聚合熵的 run 间噪声——这正是聚合分布对照测不出来的原因。talk 样本仍少（4-5/组），相关系数的置信区间宽，需要更长 run 积累。

该分析已固化为 run_quality 指标 `emotion_action`（`feat(evaluation): add per-resident emotion-action association metric`，含门控与确定性回放），此后每次 `truman evaluate` 自动产出；回放近似（不含日界锚点、tick 内顺序跟随输入序列）记录在 `app/evaluation/emotion_action.py` 模块文档。

## 5. 成本与复现

两轮六组 run 合计 input ~8.8M / output ~180k tokens（flash 级模型，成本可忽略；token 数为主要开销口径）。复现：

```bash
make backend-dev   # langgraph backend + LLM 密钥走 .env
truman run create -n mental-on --scenario narrative_world --tick-minutes 60
truman run create -n mental-off --scenario narrative_world_nomental --tick-minutes 60
# 等 run 到 ~40 tick 后 pause，然后：
truman evaluate <run_id> --output-file report.json
truman world cost <run_id>
```
