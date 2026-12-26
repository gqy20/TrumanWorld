# 联调验收

在仓库根执行 `make contracts-check`。后端[测试](../../backend/tests/tools/test_unreal_snapshot.py)创建临时运行，核对真实响应、请求号回显、模型导出与日志。UE [测试](../../tools/unreal/test_contracts.py)使用[既有公开样例](../../tools/unreal/fixtures/narrative.json)和以下增量输入。增量文件不能独立当作完整 HTTP 响应。

| 输入顺序 | 验收 |
|---|---|
| [normal](../../contracts/fixtures/normal.json) | 设置运行、速度和 tick，首帧可发布 |
| [interaction](../../contracts/fixtures/interaction.json) → [interrupted](../../contracts/fixtures/interrupted.json) | 按 agent_id 替换 activity，同时替换 object_states，每步前进一 tick，逐项核对 expected |
| 从 normal 重启，按 [disconnected](../../contracts/fixtures/disconnected.json) 轮询 | 503 保持旧画面并标记 stale，恢复后重发，下一轮确认消费，核对请求号 |

改后端还需运行 `make backend-test`，涉及数据库时加迁移与集成测试。改 UE 桥接运行 `uv run --project backend --frozen python -m unittest discover -s tools/unreal`。涉及动态表现再按[自动化手册](UNREAL_AUTOMATION.md#ue-与后端协作契约)运行 Win64 Live，记录运行号、帧、日志与截图。合并预检不能替代上述回归。
