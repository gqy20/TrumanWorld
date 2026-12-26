# 导演干预演示

在后端设置 `TRUMANWORLD_AGENT_BACKEND=heuristic`，完成迁移后启动服务。以下 PowerShell 示例每次新建一个暂停的 narrative_world，便于单独观察三种效果。如开启管理员密码，请在本机 PowerShell 设置同名环境变量。需要 UE 观察时让 Live 模式连接返回的 run ID。

```powershell
$headers = @{}
if ($env:TRUMANWORLD_DEMO_ADMIN_PASSWORD) {
    $headers['x-demo-admin-password'] = $env:TRUMANWORLD_DEMO_ADMIN_PASSWORD
}
function Send-DemoRequest($url, $data) {
    $body = [Text.Encoding]::UTF8.GetBytes(($data | ConvertTo-Json -Depth 5))
    Invoke-RestMethod $url -Method Post -Headers $headers -ContentType 'application/json' -Body $body
}
$runs = 'http://127.0.0.1:18080/api/runs'
$run = Send-DemoRequest $runs @{name='director-demo';scenario_type='narrative_world';auto_start=$false}
$base = "$runs/$($run.id)"
$base
$world = Invoke-RestMethod "$base/world" -Headers $headers
$agents = @{}
foreach ($a in $world.agents) { $agents[$a.config_id] = $a.id }
$locations = @{}
foreach ($l in $world.locations) { $locations[$l.location_type] = $l.id }
```

## 广场偶遇

```powershell
Send-DemoRequest "$base/director/events" @{
    event_type='activity';location_id=$locations.plaza
    payload=@{message='广场有临时花市，来看看吧。';target_agent_ids=@($agents.alice,$agents.neighbor)}
}
1..5 | ForEach-Object {
    Invoke-RestMethod "$base/tick" -Headers $headers -Method Post | Out-Null
    (Invoke-RestMethod "$base/world" -Headers $headers).agents |
        Where-Object config_id -In alice,neighbor | Select-Object config_id,current_location_id,movement
}
```

检查两人是否同时在广场。居民可能会先处理已有会话，邀请不强制传送或对话。通过 `GET /api/runs/{id}/director/directives` 查看 objective 为 activity 的邀请对象。省略 target_agent_ids 时保留原有全体可用配角逻辑。指定名单仅用于有地点的 activity，必须使用本轮运行的配角 ID。空名单、重复、主角或无效 ID 返回 422。

## 临时关店与异常停电

每次重新运行开头的初始化代码。先用 shutdown，再换成 power_outage。

```powershell
$event = 'shutdown'
Send-DemoRequest "$base/director/events" @{
    event_type=$event;location_id=$locations.cafe
    payload=@{message='咖啡馆临时中断营业';duration_ticks=2}
}
$intent = if ($event -eq 'shutdown') {
    @{agent_id=$agents.truman;action_type='move';target_location_id=$locations.cafe}
} else {
    @{agent_id=$agents.alice;action_type='work'}
}
1..3 | ForEach-Object {
    Send-DemoRequest "$base/actions" $intent | Select-Object tick_no,rejected,accepted
}
```

每次 actions 都推进一个 tick，无需另调用 tick。前两次关店拦截 Truman 前往咖啡馆，返回 location_closed。停电拦截店内 Alice 工作，返回 power_outage_restriction，并在 world.recent_events 公开 director_power_outage 消息。第三次动作恢复。世界快照在效果生效期间公开地点的 power_outage 和 closed_by_director 标记。[UE Live](TOWN_DEMO.md) 据此切换咖啡馆镜头和局部照明，关店本身不触发断电。

在 backend 目录可用 `uv run --no-sync pytest tests/api/test_demo_interventions.py -q` 复查。
