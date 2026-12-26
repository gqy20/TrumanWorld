# 跨端日志关联

[结构校验](../../contracts/observability/event.schema.json)覆盖后端 JSON 日志和 UE 自动化 events.jsonl，均使用 schema_version=1。部署排查见[运维手册](../operations/OBSERVABILITY.md)。

1. 先用 automation_run_id 定位本机启动，run 是其兼容字段。后端 run_id 对应 simulation_run_id，结合 tick 定位仿真步。
2. 每次 HTTP 轮询使用独立 X-Request-ID。按 request_id 串联后端日志、live.received、live.published、live.acknowledged。后者表示帧已被消费，画面表现另验。live.retry 只表示等待重试，可无请求号。
3. 未发布时查看 live.rejected、live.fetch_failed、live.outdated 或 live.disconnected。发布后超时查 live.ack_timeout。恢复时查 recovered 和同一请求号，详见[运行验收](UNREAL_AUTOMATION.md#ue-与后端协作契约)。

request_id 只供排障。模型 trace_id、决策、公开事件和 interaction_id 各有独立含义，缺少显式关联时保持未知。只记录必要标识、状态、耗时和错误类别，禁止记录密钥、Cookie、私人记忆、完整请求体及模型原文。
