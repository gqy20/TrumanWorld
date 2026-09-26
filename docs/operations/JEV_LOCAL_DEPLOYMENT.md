# Jev 本地决策端点部署（laya）

> Phase 7 配套的本地 `/v1/systemone` 兼容端点。定位：**协议/链路验证与低频试点（M2）**，不是性能或质量基线——M3 reactor 全速 tick 走官方 API。选型依据见 [product/FEATURE_JEV_COGNITION.md](../product/FEATURE_JEV_COGNITION.md) §8。

## 1. 适用环境

实测环境（2026-09-26）：36 核 Xeon E5-2686 v4 @ 2.3GHz（无 AVX512）、314GB 内存、无可用推理 GPU、根分区剩余约 32GB。laya 权重约 2GB（进 `~/.cache/huggingface`）。

无 GPU 时可用；有 GPU 时优先评估 kev / JevK5（见特性文档 §8.4）。

## 2. 部署步骤

独立 venv，与 backend 依赖隔离（决策端点是外部基础设施，类似数据库，不进 `backend/pyproject.toml`）：

```bash
uv venv ~/.venvs/jev-local --python 3.12
# 先装 CPU 版 torch，避免 uv 默认拉全套 CUDA 依赖（数 GB 且无用）
uv pip install --python ~/.venvs/jev-local/bin/python torch \
  --index-url https://download.pytorch.org/whl/cpu
uv pip install --python ~/.venvs/jev-local/bin/python 'laya[serve]' --torch-backend=cpu

# 起服务（首次调用会下载 checkpoint，约 2GB）
LAYA_HOST=127.0.0.1 LAYA_PORT=8791 LAYA_LOG_LEVEL=warning \
  ~/.venvs/jev-local/bin/python -m laya.serve
```

环境变量：`LAYA_HOST`（默认 0.0.0.0，务必绑回环）、`LAYA_PORT`（默认 8000）、`LAYA_LOG_LEVEL`。鉴权可选（bearer），本地回环可不设。

健康检查：

```bash
curl -s http://127.0.0.1:8791/health
# {"status":"ok","loaded":["english","multilingual","typed-decisions"],"device":"auto"}
```

## 3. 与后端接入

- 端点 `POST http://127.0.0.1:8791/v1/systemone`，请求体 `{model, state, questions}`，`model: "jev-latest"` 会被映射为自动路由（英文 state → english checkpoint）。
- 预期 `TRUMANWORLD_JEV_BASE_URL=http://127.0.0.1:8791`（M1 实现后生效）。
- 响应差异（client 需宽松解析）：较官方多 `answer_confidence` / `action` / `legend` / `routing` 字段；`usage.output_tokens` 恒为 0；noul 无 probabilities。

## 4. 实测数据（2026-09-26，本机）

载荷：reactor 形态 5 问题 / 19 criteria（choice×3、score、noul）。

| 场景 | 结果 |
|------|------|
| english checkpoint（max_len=512），顺序 12 次 | HTTP P50 ≈ 3.0–3.2s，P95 ≈ 3.3s，input_tokens 2560 |
| typed-decisions（max_len=1024） | ≈ 6.6s |
| english + `max_len=2048` 不截断 | 17.9s（CPU 前向吞吐 ≈ 525 token/s） |
| 并发 | server `asyncio.Lock` 串行，吞吐上限 ≈ 0.33 req/s；8 请求突发 22.9s；2 并发 5.8s |
| torch 线程 | 36 最优；72 线程过度订阅反而 5.3s |

### 4.1 并行能力实测

问"laya 能不能并行"分四层，2026-09-26 在本机逐一实测（8 个居民决策的作业量）：

| 路径 | 结果 | 结论 |
|------|------|------|
| 单 server 并发请求 | 8 请求突发 22.9s（0.35 req/s） | server `asyncio.Lock` 串行，并发只是排队 |
| `Router.predict_batch`（多 state 共享前向，为 GPU 设计） | 26.9s，**0.89x（比顺序还慢）** | CPU 上 padding 开销吃掉收益；另外要求同组 questions（Router 层可按 schema 分组） |
| 进程内多线程并发 predict | 17.7s，1.35x | torch matmul 释放 GIL，但单次推理已用满 36 线程，线程间互相挤压 |
| 多进程多端口（4 进程 × 9 线程） | 15.2s / 24 请求 43.1s，**≈1.6x（0.56 req/s）** | 9 线程下单请求延迟恶化到 5.5s；4 进程抢内存带宽（每次前向流式读 ~1.6GB fp32 权重），远非线性 |

结论：这台机器上 laya 的并行吞吐天花板 ≈ **0.5–0.6 req/s**，瓶颈是 CPU 内存带宽而非核数，堆进程/线程都无效。要吞吐只能上 GPU（官方 API，或 GPU 机器上的 kev / JevK5）。本地部署保持**单实例 + 36 线程**（单请求延迟最优，M2 低频场景最合适）。

## 5. 已知限制与注意

1. **state 截断**：english checkpoint 每序列 `max_len=512`（typed-decisions 1024），超长 state 被右侧静默截断（保留开头、丢弃结尾）。state 序列化必须把关键字段前置；本地 profile 建议 state ≤ ~400 token。
2. **串行服务**：单进程同一时刻只处理一个请求（`asyncio.Lock`），并发只会排队；不要在 tick 循环里同步等待。并行实测表明多进程/多线程也只有 ~1.6x（内存带宽瓶颈，见 §4.1），不值得为本地端点做负载均衡。
3. **置信度未校准**：english checkpoint 温度参数越界，运行时警告 confidence uncalibrated——本地 confidence 不可用于置信度路由调参。
4. 质量定位：基线 checkpoint 零样本能力有限（官方自述接近随机，微调后才可用）；本端点答案仅作链路验证，行为质量结论以官方 API 的 A/B 为准。
5. 机器仅剩约 32GB 磁盘，勿在本机尝试 27B 级权重。

## 6. 复现基准

```bash
python scripts/jev-local/make_payload.py --state-tokens 2048 --out /tmp/payload_2k.json
python scripts/jev-local/bench_http.py --url http://127.0.0.1:8791/v1/systemone \
  --payload /tmp/payload_2k.json --reps 12
python scripts/jev-local/bench_http.py --url http://127.0.0.1:8791/v1/systemone \
  --payload /tmp/payload_2k.json --reps 24 --workers 4   # 并发/吞吐
```
