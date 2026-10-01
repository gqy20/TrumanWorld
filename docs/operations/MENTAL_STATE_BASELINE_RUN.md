# 心智状态情感层基线对照实验（Phase 8 M3）

> 2026-10-01 执行，[product/FEATURE_MENTAL_STATE.md](../product/FEATURE_MENTAL_STATE.md) M3 的基线对照 run。同 seed 双 run 对照 `mental_state` 开/关，验证情绪对 LLM 行为分布的影响。结论：**效应为正且跨轮次方向一致（动作熵 +12.6%），但增量表存在饱和问题，需调参后复跑。**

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
4. **方差未测**：每档只跑一组，熵差异的统计显著性未知；调参后复跑时应每档 ≥2 组。

## 5. 成本与复现

两轮四组 run 合计 input ~4.8M / output ~110k tokens（flash 级模型，成本可忽略；token 数为主要开销口径）。复现：

```bash
make backend-dev   # langgraph backend + LLM 密钥走 .env
truman run create -n mental-on --scenario narrative_world --tick-minutes 60
truman run create -n mental-off --scenario narrative_world_nomental --tick-minutes 60
# 等 run 到 ~40 tick 后 pause，然后：
truman evaluate <run_id> --output-file report.json
truman world cost <run_id>
```
