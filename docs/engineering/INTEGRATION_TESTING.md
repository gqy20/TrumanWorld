# 联调验收

## 空间改造

六人小镇，启发式策略，无付费模型。对三个开启项目的运行逐帧比较快照与 UE Live 投影，共 193 帧，施工与座位分配共 165 次（同一人连续多帧计多次）。[复现与截图](../operations/TOWN_DEMO.md#小镇社会)。

| 条件 | 结果 |
|---|---|
| 常规 65 步，每步 5 分钟，`7452cc76-2a81-4a9b-9e7a-67f055bc5b8b` | 庭院、广场、外摆分别于 tick 4、8、19 启用。住户支付 3 元，广场合资 6 元，外摆 12 元。外摆缩减后 5 票赞成、1 票反对 |
| 受控 30 步，`--controlled`，`c692d0f5-f8e7-4368-8cb4-967bdac7b0b6` | 咖啡馆零启动资金，另含受控借款与合作。外摆未获通过，庭院付款失败，两者均未扣款。广场 4 人支持，合资建成 |
| 95 步，每步 60 分钟，`835fa6ff-92e0-4242-99a0-71c3ac1705a9` | 推进到 tick 124。广场 14 人次，外摆 8 人次，5 次收起后复开，未重复支付。咖啡馆销售 18.90 元，首次欠薪 tick 34，期末欠薪 34.10 元 |
| 同上加 `--without-projects`，`1144ec45-ecf1-48c8-b35f-f77ce9b9e153` | 咖啡馆销售 18 元，首次欠薪 tick 50，期末欠薪 21.80 元。两组期末余额均为 0 |

对照关闭三个项目，包含行为和履约变化，单组差值不能归因于某一件设施。当前外摆只提供座位，没有销量加成。后续对照应逐项开关，记录客流、排队流失、成交和欠薪持续时间。

Win64 `73983aa38330`，Live 运行 `059afe8d89874a6386b83484053d8bc2`，181.27 秒应用 21 次更新，tick 0–20。三处项目进入使用状态，无路线阻塞，启动时一条性能工具注册警告。

最终 Win64 包 `cdac49f596c9` 修正了离线启动时全岛镜头覆盖项目近景的问题。核对了庭院、广场和外摆改案、施工、启用画面。编辑器 `20261227T090144-878427Z` 通过 `TW_DESK_CHECK_OK`，含空间页、地块、预览、通行和关闭复位。无路线阻塞，编辑器有 25 条工具与插件警告。

## 小镇社会

后端 `a65af10`，新建六人小镇，启发式策略。逐帧核对 159 份世界快照与 UE Live 投影。金额单位为元。

| 条件与运行 ID | 观测 |
|---|---|
| 自主，5 分钟步长，`da2acf70-83dc-4beb-9f72-0e7b4e516a88` | 延时提案从 2 小时改为 1 小时，tick 5 以 4 赞成、0 反对、2 弃权通过，闭店从 21 点改到 22 点。tick 60 咖啡馆 85 + 12 − 5.40 − 0.90 = 90.70，办公室余额 88.65 |
| 受控，零启动资金与指定契约，`09f91a45-9cbe-4b34-8f25-b92e80a5aeb4` | 6 票反对，仍在 21 点闭店。20 元借款违约并补偿 2 元，1.50 元合作履约 |
| 自主，60 分钟步长，`dbc42bb3-6811-4b18-b540-4cd81ae63be1` | 4 个模拟日，8 笔借款还清，互助组 6 人，咖啡馆资金耗尽导致 1 份雇佣违约。未观察到自主合作出资或退组 |

Win64 包 `676cc055c7c7`，Live 运行 `a80a75fea0ac4508a49dceb2c4277fbe`。66.14 秒应用 9 次更新，tick 0–8，最大间隔 9.00 秒，无路线阻塞。启动时有一条 CsvProfilerToolset 注册警告。此项仅检查短时联动。

从仓库根目录复现，分别使用尚不存在的输出目录。运行 ID 会变化。界面操作见[小镇演示](../operations/TOWN_DEMO.md#小镇社会)。

```powershell
uv run --directory backend --frozen python -m scripts.town_replay --steps 60 --output ../tmp/auto
uv run --directory backend --frozen python -m scripts.town_replay --controlled --steps 24 --output ../tmp/control
uv run --directory backend --frozen python -m scripts.town_replay --tick-minutes 60 --steps 72 --output ../tmp/days
```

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
