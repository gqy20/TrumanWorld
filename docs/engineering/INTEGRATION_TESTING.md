# 联调验收

## 三组跨日赴约

2026-12-27 · 后端 `d0225da`。固定初始同场、seed 42、启发式策略。受控组指定首次交谈，自主组由 Alice 和 Lauren 自行发起。两组各三条分支，tick 144–152 共 54 帧通过 UE 数据桥检查。用公开 `payload.outing_id` 关联，回放只验证展示，补读和重连另测。

| 自主组同一检查点 `d9cfc008693a` | 公开记录（tick） | 次日会面 |
|---|---|---|
| 无干预 | 57 邀约、58 确认、145 出发、146 到达 | 147 广场 06:15 |
| 广场持续停电 | 145 提议换地点、146 接受、147 出发、148 到达 | 149 咖啡馆 06:25 |
| 短暂停电 | 145 提议换地点，未达成新约，恢复后执行原约 | 148 广场 06:20 |

### D1–D6 · Win64 `7978e6607f29`

- 编辑器自动化 9 项、导演工作台、UE 工具 147 项、契约 7 项通过。自主组按会面前两步至会面逐帧回放。广场斜侧镜头能避开喷泉，咖啡馆仍可能背对镜头、分桌就座。
- 六室 `232d5fa9`、递杯 `a28a75d9` 使用固定输入。取消后替换订单仅接收一次，录得 57 帧。递杯是客户端表现，不修改后端物权。
- 导演操作 `ece4b030` 70.75 秒。断线 `9eccca46` 注入两次 503 后恢复，7 次发布全部确认，6 次公开补读。雨天初始化 540 个雨滴实例和音频，未主观试听。
- 同机 DeviceCheck 帧时间中位数 / P95。RTX 4060 Laptop `3560a21d` 为 7.38 / 8.13 ms，Intel Arc `b4754972` 为 27.88 / 30.91 ms。第二台 Windows 机器待验收。
- 六人启发式 Live `760c0b3241344648919aadc79c9d4977` 连续 7200.708 秒，tick 0–1188，853 次发布全部确认，852 次补读，零错误、零阻塞。唯一警告为 CsvProfilerToolset 注册失败。窗口平均帧耗时 P95 为 9.64 ms，HTTP P95 为 438 ms。私有内存首样 2252 MB、峰值 2573 MB、末样 2539 MB，纹理由 305 增至 870 MiB。需重复相同路线区分资源预热与持续增长。

## 主线联调记录

2026-12-27 主线 `897e8cf` 合并 UE `b8ebf7f` 与智能体 `292d047`。本次沿用既有快照、导演操作和回执接口，无新增迁移。离线社交实验见[架构记录 §10.14–10.16](AGENT_WORLD_ARCHITECTURE.md)，后续跨日用例见[工程路线图](roadmap.md)。

| 验证 | 范围和结果 |
|---|---|
| 合并回归 | 后端非集成测试 1076 项、UE 工具测试 139 项通过。契约检查单独复测 7 项，计数与前两项有重叠。Ruff 和配置范围内 mypy 通过。首次回归发现离线评审测试继承本机自动导演设置，`3195b38` 将其隔离。未运行 9 项集成测试 |
| 合并后 Win64 Live | 包 `71abb17f2332`，运行 `0ecabd8df5e54e8a845045065f4b600f`，本地启发式后端，111.157 秒到第 20 步。导演控制通过，六名居民 25 个发布帧与 UE 确认一致，零路径阻塞 |
| 合并前一小时稳定性 | 同包运行 `a7b4ce89f8d847b9bc4512ccb48ef82b`，见[验收记录](../operations/TOWN_DEMO.md#demo-整体验收)。该轮验证旧后端，合并后仍需独立复测长时间运行 |
| F7 离线对照 | 七日 11 组、三十日 4 组。三十日仅种子 42，K 组有结果会话 34/168，A 组 32/191，各履约 10 次。仅限该实验设置，不能推断所有场景或模型的效果 |

复测时先运行 `uv run --project backend --frozen python tools/unreal/live_demo.py --duration 110 --verify-controls`。将输出目录传给 `tools/unreal/resident_check.py` 和 `tools/unreal/soak_check.py`。允许同一步发生多次状态变更，按请求号逐帧确认。短测不覆盖跨日履约、长时内存趋势或全新设备安装。

## 契约与回归

在仓库根执行 `make contracts-check`。后端[测试](../../backend/tests/tools/test_unreal_snapshot.py)创建临时运行，核对真实响应、请求号回显、模型导出与日志。UE [测试](../../tools/unreal/test_contracts.py)使用[既有公开样例](../../tools/unreal/fixtures/narrative.json)和以下增量输入。增量文件不能独立当作完整 HTTP 响应。

| 输入顺序 | 验收 |
|---|---|
| [normal](../../contracts/fixtures/normal.json) | 设置运行、速度和 tick，首帧可发布 |
| [interaction](../../contracts/fixtures/interaction.json) → [interrupted](../../contracts/fixtures/interrupted.json) | 按 agent_id 替换 activity，同时替换 object_states，每步前进一 tick，逐项核对 expected |
| 从 normal 重启，按 [disconnected](../../contracts/fixtures/disconnected.json) 轮询 | 503 保持旧画面并标记 stale，恢复后重发，下一轮确认消费，核对请求号 |

改后端还需运行 `make backend-test`，涉及数据库时加迁移与集成测试。改 UE 桥接运行 `uv run --project backend --frozen python -m unittest discover -s tools/unreal`。涉及动态表现再按[自动化手册](UNREAL_AUTOMATION.md#ue-与后端协作契约)运行 Win64 Live，记录运行号、帧、日志与截图。合并预检不能替代上述回归。
