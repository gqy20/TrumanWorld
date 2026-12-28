# 海滨小镇 Demo 操作指南

[镜头与人物卡](#中文导演视角) · [时间线与干预](#时间剧情与干预) · [资产重建](#从源资产重建) · [打包](#win64-便携包和冷启动验证) · [验收](#demo-整体验收) · [排障](#排查顺序)

## 本地多身份游戏

开发机需要 UE 5.9、已生成的小镇及 Studio 角色资产。编译后双击 [PlayTown.cmd](../../tools/unreal/PlayTown.cmd) 启动，也可以在仓库根目录执行：

```powershell
make ue-build
make ue-play
```

新建世界可选 6、12、30 人。继续游戏从本机存档选择世界，再选身份。进入小镇和返回菜单时会重启 UE 游戏进程，启动终端需保持打开。UE 确认首帧后开始推进。每步写入 `unreal/TrumanWorldUE/Saved/LocalWorlds/live.sqlite`，清理 Saved 前先关闭游戏并备份 LocalWorlds。

| 身份 | 操作 |
| --- | --- |
| 观察者 | 1 全岛，2 自由镜头，Tab 切换居民，8 自动跟拍 |
| 楚门 / 居民 | 从名单选择要接管的居民。WASD 步行，右键或左右箭头环视。到访后可进出开放室内，B 在咖啡馆购买 |
| 导演 | 选择地点后可停业或断电 3 步。点「导演工作台」查看人物、社会、时间线和干预记录，点「返回小镇」回到当前世界 |

顶部按钮可在同一局切换身份。P 暂停或继续。切换前先等本步结算，尚未执行的行动会取消。位置、余额和个人笔记跟随角色保存。独立客户端见 [Win64 操作指南](UE_OFFLINE_GAME.md)。

### 与居民交谈

顶部「居民」切换扮演身份。点击场景中的近邻或点左侧「附近居民」选交谈对象。双方要在同一地点、现场半径内，彼此相距不超过 2.5 米。进出地点或移动途中请等到站。对方忙碌或不信任你时可能拒答。

| 目的 | 操作 |
|---|---|
| 自由交谈 | T 输入最多 120 字。回车发送，Esc 取消。用「大家，」开头可以邀请附近其他人接话 |
| 回看 | 「交谈记录」按条翻阅最近 40 条，双方仍在附近时可继续。存档每人最多保留 60 条 |
| 调查 | E 调查，F 询问，J 翻笔记。展开后按 F 追问选中线索，或分享给在场居民 |
| 约见 | 点击「约喝咖啡」，对方提出次日 15 点见面后点「确认赴约」。仍在接管时需自己前往，交还后居民可自主赴约 |
| 借款或合作 | 例如「可以借我十元吗」。核对条款后输入「确认借款」或「确认合作」，等待账本结算。输入「取消」撤回待确认提议 |
| 保持距离 | 「别来找我」会影响关系和既有约定。请留意交谈记录中的结果 |

输入「咖啡太贵了」可反馈价格意见，实际调价取决于库存与经营。以上意图使用有限的中文规则。独立包默认离线。真实模型抽测只在隔离的开发后端启用。

### 设施与导演

在咖啡馆入室后点柜台或咖啡机拿取样品，选咖啡机冲泡，再点座位坐下、使用物品。B 另行下单购买，以成交回执为准。物品按背包顺序使用或赠送，背包上限 8 件。座位、办公桌和房门的菜单随场景变化。

导演工作台支持暂停、单步、变速、天气切换、每日补充一次已领取的免费样品。样品与商店库存分开。「剧情时间线」可筛选和追踪，回放按时间顺序显示最近 12 条公开事件摘要。回放期间世界保持原来的运行或暂停状态。H 隐藏或恢复界面。

`make ue-play POPULATION=30 ROLE=director` 直接新建本地存档。人数可选 6、12、30，身份为 observer、truman、resident 或 director。

## 步行与避障

小镇以实际绘制的道路、广场、门前铺装和步道为通行面。新建步道时同步登记 `Streets.Road` 或 `Streets.Pave`，有实心底座的街具登记到 `Streets.Obstacles`。只计算树干等行人高度的障碍。建筑沿用已加余量的外轮廓。街道网格间距 10 cm，静态街具预留 32 cm 身体半径和 8 cm 网格误差。室内沿用家具与门廊路线。

- `make ue-test` 检查斜路、灯杆、草坪、封路、滑动和居民让行。
- `make ue-showcase` 观察楚门从公寓出发、沿街折返和进出建筑。查小镇日志的 `TW_STREET_GRID`、`TW_STREET_ENTRY`、`TW_PLAYER_WALK`、`TW_PLAYER_STOP`。`TW_STREET_CONNECTED` 汇总 6 个入口之间的 15 组通路。入口 offset 表示门廊与最近可通行点的距离（厘米），非零时检查铺装与相邻障碍。出现 `TW_PATH_BLOCKED` 或 `TW_ROOM_BLOCKED` 时按人物与路段复核。

## 离屏演示

`make ue-showcase` 使用临时存档，包含增量构建、菜单、30 人世界和[录制验收](UE_HUD_RECORDING.md)。两段原片各自保留，成片在第二个运行目录的 `Showcase.mp4`。

点击“保存并返回”后，宿主暂停世界并释放身份。已排队但未执行的行动会随释放失效。异常断开时，角色租约在最后一次续期 60 秒后过期。单机宿主可重新选择身份，存档由同一个人管理。

加 `--check menu` 验证四页菜单，加 `--check live` 用临时库验证 30 人世界的楚门视角。此入口使用本地规则，无需模型密钥。独立包使用 `make ue-package-test` 验收。

## 已有 Windows 包

完整解压后运行 `Check.cmd` 校验文件，双击 `Launch.cmd` 选择模式。仓库内的包位于 `dist/UE-Demo/Windows/`。请保留同目录下的 `scene.json`、程序和资源包。

| 想看什么 | 入口 | 数据来源 |
| --- | --- | --- |
| 从清晨到夜晚的一天 | 双击 `StartDemo.cmd` | 本地快照和 23 幕编排，默认 600 秒。画面标注 `SCRIPTED DEMO` |
| 自由查看街景、人物和室内 | 双击 `Director.cmd` | 同一份快照，画面标注 `SNAPSHOT`。居民不会随仿真推进 |
| 直接看居民自主互动 | 在仓库双击 `tools/unreal/LiveDemo.cmd` | 需要本机 uv、已安装依赖的 backend 和上面的 Windows 包。每次启动一个独立的临时小镇 |
| 观察真实运行中的居民和干预结果 | 在仓库运行 [`launch --run-id … --director`](#win64-便携包和冷启动验证) | Python 桥接程序读取后端世界状态。需要同版本的地图和 `bridge.json` |

离线剧情覆盖 06:00–23:00，不调用智能体，也不写入存档。

离线编排中，主角会走出住宅、进入咖啡馆、从咖啡馆离开。镜头在门外俯拍时切换剖面与外墙。窗边喝咖啡时，右手拿起桌上的杯子，饮用后放回原位。其他建筑仍按分镜切换。用 `--story 60 --verify-story` 验收时同时检查三次过门和伸手、拿起、放下、归位四个状态。

### 键盘

先单击游戏窗口取得焦点。数字键用主键区。

| 按键 | 效果 |
| --- | --- |
| `1` / `2` | 全岛 / 自由镜头。自由镜头用 `WASD` 平移，`Q` 降低、`E` 升高，方向键旋转 |
| `3` / `4` / `5` | 跟拍 / 肖像 / 对话。对话机位尝试纳入附近另一名居民 |
| `6` / `7` / `8` | 室内剖面 / 咖啡馆街景 / 活动跟踪。活动跟踪适合 Live 中的动作变化 |
| `Tab` / `8` | 切换居民并跟随其所在房间 / 恢复自动选镜 |
| `H` | 隐藏或恢复 HUD，便于观察和录制 |
| `Ctrl+1` 至 `Ctrl+6` | 依次查看住宅、公寓、咖啡馆、办公室、医院和商场 |
| `Ctrl+E` / `Ctrl+0` | 开关当前室内的门 / 返回室外。每处门的状态独立 |
| `F8` | 静音或恢复环境声、脚步和杯子音效 |
| `F9` / `F10` | 在晴、阴、雨之间切换 / 将画面时刻往后调 3 小时。不会改变后端时间或地点供电 |
| 空格 | 暂停或继续编排与角色动作，不暂停 Live |

编排会在下一幕重新指定演员和镜头，并持续更新光照。长时间观察某个细节请使用手动导演模式。离线切换视图不指挥居民入座或进屋。Live 按居民实际所在地点创建房间，镜头一次显示一处剖面，其他房间保留人物动作、道具状态和占位。

### 中文导演视角

从启动器选择自由导演，或在 Live 连接后进入导演模式。离线快照不会推进世界。顶部显示天气、时间和运行状态，断线时显示「连接中断」。左下角可收起动态面板。界面只读取公开状态，切换镜头不会改变模拟速度或居民决策。

| 操作 | 效果 |
|---|---|
| 右上角「沉浸」 | 依次切换沉浸、观察、导演。沉浸突出当前对话和焦点，观察补充周围居民动作与进度，导演增加交互对象 |
| 全岛远景 | 除焦点外，最多标出两位发言者的姓名。其余居民用图标或圆点表示。悬停、拉近镜头或切至导演模式可查看详情 |
| 点击头顶对白 | 展开同一会话的公开记录。长句每 4.5 秒换页，可在详情中手动翻页 |
| 点击居民或右下角「居民」列表 | 跟随目标并打开人物卡，Tab 切换到下一位。点所在地点或近期对话对象可以跳转 |
| 全景中点击建筑标记或选择「地点」 | 查看六处室内或定位广场。面板显示临时关闭、停电与在场居民，点姓名可跟拍 |
| 右上角或地点面板「导演工作台」 | 选择目标地点、临时关闭或区域停电，持续 1、2 或 4 个模拟步。核对后再确认提交 |
| 室外右键拖动、中键拖动、滚轮 | 旋转、平移、缩放。拖动进入自由镜头 |
| 1 到 8 或底栏 | 全景、自由、跟随、特写、对话、室内、街景、自动 |
| H | 隐藏或恢复界面 |

人物卡按居民 ID 展示公开姓名、职业、当前位置、动作和最近两条相关公开对话。移动目标不算在场，缺失位置显示未知。地点卡按同一地点 ID 统计在场人数，最多列出六人。旧版快照缺少公开资料时需重新生成场景才能补齐。

### 时间、剧情与干预

双击 [LiveDemo.cmd](../../tools/unreal/LiveDemo.cmd) 创建允许操作的临时小镇。离线快照、普通 `launch --run-id` 和断线时只读。已有运行如需写入，在仓库根目录使用下列命令。仅对自己有权修改的本机运行开启，变更会保留在存档中。

```powershell
uv run --project backend --frozen python tools/unreal/package_demo.py launch --director --api http://127.0.0.1:18080/api --run-id $runId --allow-control
```

启用写保护时，先在当前进程环境中设置 `TRUMANWORLD_DEMO_ADMIN_PASSWORD`，不要把值放进参数或提交到仓库。写入目标限定为本机 IPv4 回环地址。桥接程序持有凭据，UE 只通过本次运行的指令文件发送操作。

| 入口 | 用法 |
|---|---|
| 左上角时间控制 | 暂停后点「单步」推进一个模拟步，再点「继续」。可选 0.25、0.5、1、2、4、8 倍，显示值取自后端。镜头在暂停时仍可移动 |
| 左下角「时间线」 | 按交谈、行程或当前人物筛选，翻页回看本次连接观察到的最近 128 条公开事件。点人物跟拍，点地点切镜。不会回滚存档或重演过去的三维画面 |
| 时间线「追踪」 | 筛选共享公开关联号的记录。点上方「全部」退出。补读只更新时间线，不播放旧动作和旧气泡 |
| 导演工作台 → 干预记录 | 查看最近 32 项临时关停和停电。选择生效中的记录，点「撤销」并确认，解除后续限制，已发生的行动不回滚。期间离场仅表示时间上的关联 |

同一时间只发送一条指令。受理后仍要核对地点卡或工作台的实时状态。桥接将运行 ID 和请求 ID 记入用户目录的 `Saved/Automation/director.sqlite`。仅当停业或停电请求收到 HTTP 409 且错误码为 `RUN_TICK_IN_PROGRESS`，即后端明确拒绝入队时，才沿用原请求 ID，间隔 0.25、0.5、1 秒各重试一次，记录 `director.tick_busy`。超时、崩溃或结果未知后不会重发，先核对世界状态和记录。手动重新操作会产生新请求。旧后端缺少历史接口时仍可观察世界。

## 从源资产重建

以下命令在 Windows PowerShell 的仓库根目录执行，按顺序共七步。使用已有 GLB 全程无需调用 Tripo。重新打包前备份本机保存的原件和任务记录，尤其是 `unreal/TrumanWorldUE/Saved/Automation/`。不要清空该目录或手改 `Content/Generated/`。

### 1. 核对环境和源文件

需要 Git LFS、uv、Node.js 24、pnpm、Blender 5.2、UE 5.9 和 Visual Studio 的 x64 C++ 工具链。把两个可执行程序的路径换成本机安装位置，后续段落共用这些变量。

```powershell
$env:UE_ROOT = 'G:\EPIC\UE_5.9'
$env:BLENDER = "$env:USERPROFILE\.local\bin\blender-5.2.0-windows-x64\blender.exe"
$u = (Resolve-Path unreal/TrumanWorldUE).Path
$out = "$u/Saved/Automation"
$editor = "$env:UE_ROOT/Engine/Binaries/Win64/UnrealEditor-Cmd.exe"
$src = 'art/tripo/narrative_world'
function Invoke-TownTool {
    & uv run --project backend --no-sync python @args
    if ($LASTEXITCODE) { throw "执行失败 $args" }
}
git lfs pull
make install
make assets-world
make ue-build
Invoke-TownTool scripts/assets/blender/build_street_lods.py "$src/demo" --demo --plan
```

| 来源 | 所需文件 |
| --- | --- |
| `$src/buildings`、`$src/street` | [七栋建筑、七件街景和四件自然模型](../references/streetscape/README.md)及对应的 Studio 记录 |
| `$src/demo` | [候选清单和到货规则](../../art/tripo/narrative_world/demo/README.md)。`catalog.json` 列出 60 项，`studio.json` 和同名 GLB 决定实际到货项 |
| `$out/HarborCafe` | `coffee_machine.glb`、`cup.glb`、`chair.glb`、`plant.glb`、`tv.glb`，保留对应的 `studio.json` |
| `$out/Alice-C` | [Alice 的绑定原件](../references/characters/alice/README.md) `Alice-UE5.glb` |
| `$out/StudioCast/<角色 ID>` | [另外五名角色](../references/characters/README.md)各自的 `rig.glb`，ID 为 `bob`、`neighbor`、`friend`、`spouse`、`truman` |

仅检出仓库无法恢复 `Saved` 内的原件。缺失时从本地备份或已有任务恢复；已有角色 `optimized/character.glb` 和对应 `manifest.json` 时可跳过该角色的 Blender 步骤。离线计划检查本地账本与文件哈希，不查询会员余额。

### 2. 生成建筑、街景和新增模型的三档 LOD

```powershell
Invoke-TownTool scripts/assets/blender/build_street_lods.py "$src/buildings"
Invoke-TownTool scripts/assets/blender/build_street_lods.py "$src/street" --props
Invoke-TownTool scripts/assets/blender/build_street_lods.py "$src/demo" --demo
```

三组分别写到 `$out/Buildings`、`$out/StreetProps`、`$out/Demo`。最后一条处理已到货且通过校验的全部模型，尚无到货时跳过。每档都从原件减面，重新生成原件后必须重建对应 LOD。

### 3. 生成咖啡馆清单并导入场景

先运行五件道具的 `lod`，从这次命令输出的首条 JSON 读取运行 ID。成功后把 **UE 读回的 `ue-lods.json`** 复制为 `CafeProps.json`。同目录的 `lods.json` 只记录 Blender 产物，缺少 UE 网格路径。

```powershell
$result = @(Invoke-TownTool tools/unreal/ue.py lod --folder "$out/HarborCafe")
$lod = ($result[0] | ConvertFrom-Json).run
if (-not $lod) { throw '未取得咖啡馆 LOD 运行 ID' }
Copy-Item -LiteralPath "$out/runs/$lod/ue-lods.json" -Destination "$out/CafeProps.json" -ErrorAction Stop
make ue-import
```

已有成功的 `lod` 运行及其 UE 资产时，可直接使用该运行 ID 复制清单。完整导入先生成基础场景，然后合并咖啡馆道具、分批导入 Demo，最终更新 `$out/models.json`。每批最多 4 件，独立启动 UE，避免纹理在同一进程中累积。

基础场景已就绪后，如新增两件模型，可只执行以下命令。若上次导入中断，省略第二条的 `--names A01 D01` 即可检查并补齐所有已减面的模型。

```powershell
Invoke-TownTool scripts/assets/blender/build_street_lods.py "$src/demo" --demo --names A01 D01
make ue-import UE_ARGS="--demo-only --names A01 D01"
```

增量导入会核对原件、三档哈希、面数、UE 文件与 `$out/Demo/ue-lods.json`。同一工程请串行运行导入。临时缺少模型时部分装饰会省略或使用基础几何体，成功出图不能证明全部 60 项已到货。

### 4. 重建六名居民和动作

```powershell
make ue-characters
$folders = @("$out/Alice-C")
foreach ($id in 'bob','neighbor','friend','spouse','truman') {
    $folders += "$out/StudioCast/$id"
}
foreach ($folder in $folders) {
    & $env:BLENDER -b --python-exit-code 1 -P scripts/assets/blender/retarget_alice.py -- $folder
    if ($LASTEXITCODE) { throw $folder }
}
foreach ($mode in '-TWAliceSample','-TWStudioCast') {
    & $editor "$u/TrumanWorldUE.uproject" -unattended -nop4 -NullRHI -run=pythonscript "-script=$u/Content/Python/import_characters.py" $mode
    if ($LASTEXITCODE) { throw $mode }
}
```

`characters` 生成基础 `characters.json`。精制版先导入 Alice，再读取 `Alice-C/optimized/imported.json` 合并另外五名角色，输出 `StudioCast/imported.json`。检查六人及每人 18 段动作。单独运行 `ue.py check` 不会替代上述 Studio 角色和道具导入。

### 5. 查看全镇和六处室内

```powershell
foreach ($view in 'Island','Garden','Lane','Coast','Pier','Home','Flat','Cafe','Office','Clinic','Mall') {
    make ue-snapshot VIEW=$view
}
Invoke-TownTool tools/unreal/town_benchmark.py --view Island
```

每次截图独立保存到 `$out/runs/<运行 ID>/Snapshot.png`。检查门口、桌椅、人物比例、遮挡和海面。固定机位基线另存 `baseline.png`、`baseline.csv` 和 `town.json`，不能由单个机位推断整场帧率。

开发时可用一份新的全镇投影直接播放，无需等待打包。不要把截图命令用的 `-TWCapture` 带入播放进程。

```powershell
$result = @(make -s ue-snapshot)
$shot = ($result[0] | ConvertFrom-Json).run
& $editor "$u/TrumanWorldUE.uproject" /Engine/Maps/Entry -game -windowed -TWSnapshot "-TWEvidence=$shot" -TWDemo -TWDemoSeconds=60 -TWDemoExit
```

去掉 `-TWDemoSeconds=60` 恢复正常速度，去掉 `-TWDemoExit` 保留结束画面。手动取景时把最后三个演示参数换为 `-TWDirector`。

### 6. 连接 Live 并核对干预反馈

先执行 `make ue-build`。该命令编译编辑器，并通过 `resident_tree.py` 生成 `/Game/Generated/Automation/ST_Resident`。这个资源和其他生成资产一起打包。出现 `reason=state_tree` 时检查 `resident-tree.log` 和 `TW_RESIDENT_TREE_READY`，重新生成后再打包。

本地自主演示每 7 秒推进一个时步。数字键 3、4、5、8 可跟随居民进出建筑。切镜不再要求其他居民先离场。后台房间隐藏画面并关闭灯光和碰撞，仍执行动作和交互。手动观察时可使用 `--view Clinic` 或 `--view Mall` 固定机位。

核对行为时按居民 ID 和时步查找 `TW_STATE_TREE`、`TW_ROOM_ROUTE`、`TW_RESERVE`、`TW_OCCUPIED`、`TW_USE`、`TW_RELEASE`。预约不等于已经使用，需等人物走到工位。后端已指定的资源优先，UE 的备用站位只供画面使用。路线失败检查 `TW_PATH_BLOCKED` 与 `TW_ROOM_BLOCKED`。

想先看自主互动，可以直接运行 `uv run --project backend --no-sync python tools/unreal/live_demo.py`。脚本在本机随机端口启动 heuristic 后端，使用临时 SQLite，关闭 UE 后自动退出并清理临时库。不会加载日常数据库和模型密钥。带 `--duration 32` 可离屏检查启动和退出。需要保留剧情或用控制台干预时，请改用下面的已有运行。

自动镜头下，左下角按时间显示同一会话、移动或活动最近的 2–4 条公开事件，金色为最新一条。数字表示仿真时步。发言来自公开原文，长行按屏幕宽度截断。只有当前时步仍有相关事件时才展示。没有关联记录时回到普通跟踪，断线时以左上角连接状态为准。排查镜头来源可在 `packaged.log` 中按 `TW_LIVE_STORY` 的事件 ID 对照后端。

按[导演干预演示](DEMO_INTERVENTIONS.md)启动后端并新建 `narrative_world`。将返回的运行 UUID 填到另一终端的 `$runId`。暂停的运行需要在控制台启动或逐步推进。

```powershell
$runId = Read-Host '输入后端运行 UUID'
uv run --project backend --no-sync python tools/unreal/ue.py live --studio-cast --run-id $runId
```

桥接读取 `GET /api/runs/{id}/world`。控制台在世界信息面板的「导演干预」中操作，写保护启用时需先解锁。可选广场活动并邀请 Alice 和邻居，观察两人当前位置。也可以分别向咖啡馆发起 2 个时间步的关店或停电，核对事件和动作拒绝原因。

`queued` 表示后端收到请求。是否到场、是否执行和结果是否成功要看后续世界状态及干预明细。邀请不保证两人交谈。Live 的位置和动作由 Python 仿真决定，不能与编排同时运行。

Live 加 `--director` 默认自动选镜。咖啡馆停电或关店优先切到店外，其次跟随对话和居民活动，无活动时回到全岛。按 1–7 或 Tab 手动接管，按 8 恢复自动跟踪。查看 `TW_AUTO_SHOT` 可核对时步、镜头和选镜原因。当前跟踪最新快照，轮询间隔内开始又结束的事件可能不会入镜。

六处室内按运行中的地点 ID 分区停电。停电时室内灯和建筑中心 380 厘米内的局部灯熄灭，环境光保留。复电后室外灯按时间恢复。自动切镜只响应咖啡馆的停电和关店，其他地点用 `--view` 指定机位观察。

验收时先启动 Live，再在控制台对目标地点发起持续 6 个时步的停电。查看 `TW_TOWN_POWER` 中的地点 ID 和 `TW_INTERIOR_POWER` 中的 powered 值，应先从 1 变为 0，复电后回到 1。两处住宅共用 home 类型，检查其中一处停电时另一处保持供电。

### 7. 打包并验收

```powershell
make ue-package
Invoke-TownTool tools/unreal/package_demo.py launch --capture
Invoke-TownTool tools/unreal/package_demo.py launch --story 60 --verify-story
```

打包使用 Win64 Development，依赖动态加载的生成资产和引擎基础几何体。输出到 `dist/UE-Demo/Windows/`。当前 Shipping 配置不包含快照与 Live 入口。替换模型、修改场景或更新程序后需重新打包，单独替换 JSON 不会更新已烘焙的模型。

双击 `dist/UE-Demo/Windows/Launch.cmd` 打开图形启动器，可选离线演示、自由导演或 Live。Live 填写后端 API 根地址（默认 `http://127.0.0.1:18080/api`）和已有运行 UUID，连接参数不落盘。发行目录内有独立 Python、Tk、只读地图与桥接脚本，目标电脑无需安装开发环境。启动器可打开本机运行日志目录。

## 录制导演画面

Win64 包构建后，准备好 PATH 中的 ffmpeg。使用新的输出文件名。回放依次读取同一次运行的编号快照，经过 UE Live 桥，不调用模型。Live 命令启动独立的本地启发式运行。

```powershell
uv run --project backend --frozen python tools/unreal/package_demo.py launch --archive-frames tmp/space-run --record tmp/space.mp4 --society projects
uv run --project backend --frozen python tools/unreal/live_demo.py --duration 145 --record tmp/live.mp4 --society business
```

只录 UE 画面与界面，无声音。使用与脚本同版的 Win64 包。归档录制需要 ffmpeg 和 ffprobe，按 30 fps 固定步长推进，每帧采集一张 PNG，完整解码核对帧数和时长后发布。每个普通状态展示 1.6 秒，工程变化和末状态展示 4.5 秒。渲染耗时可能显著长于成片，长录像应按归档片段分批导出。实时 Live 仍按实际采集时间编码，24 fps 输出会重复帧。

旁边的 `.timeline.json` 用 `timeline` 标记成片章节，`engine` 统计实际引擎帧时间，`capture` 统计 PNG 落盘间隔。两者以真实时间计算，不能用成片帧率代替。原始 PNG 在启动时打印的运行目录中，确认成片并归档需要的素材后再回收。

## 常住人口

Web 新建运行时选择海湾小镇的常住人口。默认 6 人，可改为 12 或 30 人。对应 `POST /api/runs` 的 `ordinary_residents` 为 0、6 或 24，扩容仅支持开启 `seed_demo` 的 `narrative_world`。现有运行不变。

```powershell
uv run --directory backend --frozen python -m scripts.town_replay --ordinary 6 --steps 60 --tick-minutes 15 --output ../tmp/town12
uv run --directory backend --frozen python -m scripts.town_replay --ordinary 24 --steps 23 --tick-minutes 60 --output ../tmp/town30
uv run --project backend --frozen python tools/unreal/package_demo.py launch --archive-frames tmp/town30 --record tmp/residents.mp4 --director
```

两组分别检查分时行动和跨日恢复。比较人口影响时，固定步长、步数和种子，仅改变 `--ordinary`。输出目录和录像均须使用新名称。

## 小镇社会

在仓库根启动本机六人 Live。默认进入经营页，关闭窗口即清理本轮临时数据库。

```powershell
uv run --project backend --frozen python tools/unreal/live_demo.py --society business
```

已有 Live 运行可在 `package_demo.py launch` 加 `--society business`、`issues`、`contracts`、`organizations` 或 `projects`。该选项打开导演面板，不授予写权限。旧存档和未提供社会数据的离线样例没有“小镇社会”入口。

| 操作 | 观察内容 |
|---|---|
| 左上角「小镇社会」→ 经营 | 翻页看各场所资金、收入、成本、工资和欠薪。点居民卡「个人收支」切换观察对象 |
| 议事 | 区分讨论立场、表决票数和最终生效时间。临时停电或关店优先 |
| 契约 | 借款和合作按总金额显示，雇佣按每模拟分钟工资显示。到期和补偿以实际记录为准 |
| 组织 | 查看共同资金、成员及职责。点击姓名进入人物卡，面板内滚轮翻页 |
| 追踪 | 仅在当前公开时间线存在关联事件时出现。补读更新历史，不重放交付 |
| 空间 | 看现场聚焦项目。地块显示三处边界，预览临时显示拟建模型，通行显示预留侧白线。翻页或关闭时退出预览 |

在根目录复现外摆。第一次命令生成 66 帧离线运行，第二次校验每帧和 Live 投影并导出一个镜头。两处输出路径都应尚不存在。若第 20 步尚未提案，改用后续已出现项目的步数。

```powershell
uv run --directory backend --frozen python -m scripts.town_replay --steps 65 --output ../tmp/space-run
uv run --project backend --frozen python tools/unreal/project_check.py tmp/space-run --tick 20 --focus terrace --output tmp/terrace.json
uv run --project backend --frozen python tools/unreal/package_demo.py launch --scene tmp/terrace.json --society projects
```

实时模式使用 `uv run --project backend --frozen python tools/unreal/live_demo.py --society projects`。新运行从无改造开始，翻页查看后续项目。

Web 导演控制台从「世界信息」进入「小镇社会」。界面展示居民的决定，导演不能代投票。演示使用启发式策略，议题范围、表决条件与可签契约由场景限定。

## Demo 整体验收

合并后的版本和结果见[主线联调记录](../engineering/INTEGRATION_TESTING.md)。

<details>
<summary>2026-12-27 设备数据与三轮长测记录（智能体 F7 合并前）</summary>

2026-12-27 本机 Win64 Development 验收使用三个独立进程，每轮运行约一小时。证据目录为 `build/automation/TrumanWorldUE/Saved/Automation/runs/<运行 ID>`。

| 运行 ID | 实测秒数 | 结果 |
| --- | ---: | --- |
| `fa0e4a7d635f4fe28540fa447f5a123f` | 3611.059 | 未通过。第 95 步起 Truman 离开办公室时被邻楼边界困住，共 304 条重复阻塞、一次额外读取超时 |
| `236a815ff605408bbcb23a29189eb363` | 3611.164 | 寻路修复后零阻塞、410 帧确认，仍有一次额外超时，恢复后继续到第 576 步 |
| `a7b4ce89f8d847b9bc4512ccb48ef82b` | 3611.046 | 包 `71abb17f2332` 通过。第 580 步结束，413 帧发布、应用和确认一致。两次注入的 503 后恢复，无额外断连、阻塞或错误 |

最终轮六人均完成动作和动画切换。按交互去重后，工作 100、移动 114、交谈 145、倾听 191、喝咖啡 36、休息 1109。最大推进间隔 11.625 秒。3227 次成功轮询中位数 34 毫秒、P95 为 486 毫秒、最慢 2108 毫秒，本轮未触及原 3 秒时限。355 个窗口的平均帧间隔中位数 8.342 毫秒、P95 为 12.726 毫秒。进程私有内存每十分钟中位数依次为 2335.9、2463.5、2464.6、2477.2、2508.7、2522.4 MiB。仍需长时重复场景检查增量来源。日志有一条已知的性能工具注册警告。

同包串行实测 D3D12 SM5，Intel Arc Graphics 驱动 32.0.101.8243，帧间隔中位数 29.34 毫秒、P95 为 32.81 毫秒（`8bc5bf2ac7a54b1d9e1656cbdf36fb91`）。RTX 4060 Laptop 驱动 621.14，分别为 7.52 和 8.79 毫秒（`11f595e20045483abc31546e71ee88f5`）。初版在同时运行 Live 时 Intel 退出超过 180 秒，保留为并发风险。独立控制测试 `5d811fe35c1a4399afcbe1b46c609d87` 完成停业、暂停、取消、单步、两倍速和恢复。409 冲突重试另有单元测试。

</details>

**设备复测**　完整解压后先运行 `Check.cmd`，再双击 `DeviceCheck.cmd`。多显卡电脑在 PowerShell 运行 `.\DeviceCheck.cmd --adapter 0`，根据 UE 枚举编号逐块测试，编号因机器而异。关闭其他 UE 实例后串行测试。脚本使用包内 Python，核对发行清单、实际 D3D12 设备、六名居民各四档缓存蒙皮和六个表情目标，记录岛屿 1080p 离屏预热 240 帧后 360 帧的数据。设备被替换、软件渲染、退出超时等均判失败。保留输出路径下的 `device.json`、`director.log`、`baseline.csv` 和 `baseline.png`，目检场景是否完整。独立电脑还要复测安装、窗口输入和 Live。

**长时联调**　在仓库根目录执行以下命令，使用当前代码的 FastAPI、临时 SQLite、`narrative_world` 与启发式居民，不读取开发库或调用付费模型。记录终端输出的运行目录，替换下方示例路径。

```powershell
make ue-live UE_ARGS="--duration 3610 --verify-reconnect"
$run = 'build/automation/TrumanWorldUE/Saved/Automation/runs/<运行目录名>'
uv run --project backend --frozen python tools/unreal/soak_check.py $run --min-seconds 3600 --verify-reconnect
uv run --project backend --frozen python tools/unreal/resident_check.py $run
```

长测从 UE 首次应用世界快照计时到正常结束。默认要求非暂停期间世界推进间隔不超过 60 秒、无倒退、无路径阻塞和错误。两条命令同时启用 `--verify-reconnect` 时，要求恰好两次 503、冻结、恢复并确认恢复帧。普通稳定性测试同时去掉该参数，任何断连都会失败。内存每约 10 秒采样，比较第 7–12 次与最后 6 次的中位数，单位 MiB。另记录纹理占用与 HTTP 轮询时延。单轮增量需要结合资源加载和后续趋势分析，不能单凭首尾差值判定泄漏。

每个 `TW_TOWN_HEALTH` 窗口通过累计帧数与 UE 时间差计算平均帧间隔。`window_mean_frame_ms.p95` 表示窗口均值的第 95 百分位，不能用于推断单帧卡顿。连接超时仍为 3 秒，本地回环世界快照的读取超时为 7 秒，分别统计成功请求的峰值、超过 3 秒次数及掉线时的失败阶段和耗时。远程世界和导演写入不使用此调整。

居民检查按模拟运行 ID、请求 ID、步数和居民 ID 对齐后端公开投影、UE 应用、确认帧与 StateTree。核对进入状态时的意图、地点和交互 ID，六人都要有执行和动画切换证据。动作按居民、交互 ID 和意图去重，移动计入接近阶段。出现路径阻塞直接失败。日志不采集私有思考或对话正文。状态一致性不能证明肢体接触、寻路避让或叙事质量。

### Win64 便携包和冷启动验证

<details>
<summary>P3.6 冷启动故障与基准数据</summary>

P3.6 本机复测使用 RTX 4060 Laptop、D3D12 SM5、Win64 Development。旧运行 `7da49218253b475083c9e6321c7f01de` 在第 4 帧触发 `FMorphVertexBufferPool::GetReadingIndex` 断言。切换蒙皮路径后，在调整超宽屏相机前完成以下 1080p 基准。六次启动均记录了六名居民，每人四档缓存 LOD、六个表情目标。

| 镜头 | 启动次数 | 导演就绪（秒） | 各轮帧间隔中位数（毫秒） | 最差一轮 P95（毫秒） |
| --- | ---: | ---: | ---: | ---: |
| Office | 3 | 5.50–8.63 | 8.11–8.19 | 9.61 |
| Island | 3 | 6.17–6.77 | 7.51–7.59 | 9.20 |

相机调整后，1920 × 810、1280 × 960、960 × 540 均通过 `TW_DESK_CHECK_OK`。最终包 `17cb758c3e11` 解压校验后离线启动成功，Live 运行 `807674d81dec4e6b88df7bca56053e5f` 通过控制检查，到第 9 步结束，无路径阻塞。日志仍有一条 `PerfToolset.CsvProfilerToolset` 注册警告。其他显卡和全新系统待复测。

</details>

修改过着色器设置后必须重新执行完整的 `build`。构建成功后在仓库根目录执行以下命令。

```powershell
make ue-release
uv run --project backend --frozen python tools/unreal/director_benchmark.py --runs 3 --view Office
uv run --project backend --frozen python tools/unreal/director_benchmark.py --runs 3 --view Island
```

发行脚本依据 UAT 清单和已烘焙资源收集文件，重新放入随包启动器，生成 `dist/UE-Demo/TrumanWorld-Win64-<指纹>.zip` 和 `.zip.sha256`。版本指纹来自文件内容，与 Git 提交号独立。收包后可用 `Get-FileHash -Algorithm SHA256` 对照文件摘要，完整解压后在 TrumanWorld 目录双击 `Check.cmd` 校验清单。启动器标题显示内容版本，安装会校验源目录和安装副本。文件摘要用于检查损坏，不能代替对发布者身份的验证。

UE 5.9 的 `SkeletalRenderGPUSkin.cpp` 在使用内联蒙皮的桌面渲染路径上会开启表情顶点双缓冲。旧版崩溃堆栈显示读取了尚未更新的首个缓冲区。项目使用 `r.SkinCache.CompileShaders=2`，只编译计算蒙皮缓存路径，保留表情和 LOD。快照和 Live 用同一入口绑定骨骼模型。每名居民的 `TW_SKIN_PATH` 应有 `inline=0`、`lods=cached` 且至少一档。出现 `TW_SKIN_UNAVAILABLE` 时先核对硬件、RHI、配置和烘焙包是否一致。不要混装旧版资源。

每轮基准新建游戏进程，保留操作系统、驱动和着色器缓存。计时从启动进程到 `TW_DESK_READY`，不等同于首帧呈现。离屏 1920 × 1080 预热 240 帧后采 360 帧，记录帧间隔和可用的 GPU 时间。批次 JSON 和每轮目录位于 `build/automation/TrumanWorldUE/Saved/Automation/runs`。可附加 `--live <已成功结束的 Live 目录>`，从独立的 Live 会话读取 HTTP 时延，不能把该时延当成单步仿真 CPU 时间。截图为采样后的场景底图，界面另用导演检查验证。

可直接从完整目录运行，也可用 `Install.cmd` 安装到 `%LOCALAPPDATA%\Programs\TrumanWorld` 并添加开始菜单入口。同名目录或入口已存在时会停止，请先核对旧安装。安装不复制调试符号和 Saved。缺少 VC++ 运行库时先安装包中 Engine/Extras/Redist 下的 x64 运行库。分发前保留随包许可证并核对素材授权。

以下命令按需单独运行。默认包路径可用 `--package` 指向另一份完整的 Windows 目录。

```powershell
Invoke-TownTool tools/unreal/package_demo.py launch --story
Invoke-TownTool tools/unreal/package_demo.py launch --director --hour 18
Invoke-TownTool tools/unreal/package_demo.py launch --run-id $runId --director
Invoke-TownTool tools/unreal/package_demo.py launch --run-id $runId --view Cafe --duration 32
Invoke-TownTool tools/unreal/package_demo.py launch --run-id $runId --duration 20
```

`--story` 默认播放 600 秒并自动退出，接受 1 至 3600 秒。加速仅用于检查流程，无法代表正常节奏和动作质量。`--verify-story` 离屏运行，检查 `TW_DEMO_DONE`。`--capture` 与 `--duration` 分别输出快照和 Live 截图。自定义 `--scene` 要传经投影的 `scene.json`，原始 API 世界响应应交给 `ue.py snapshot --fixture` 处理。

固定镜头可以用 `launch --view Cafe --hour 11 --capture` 单独出图。可选机位包括 Island、Coast、Pier、Lane、Garden、Home、Flat、Cafe、Office、Clinic 和 Mall。固定镜头可以与 Live 配合，和导演、脚本互斥。

### 导演界面自动化检查

在临时库执行 `uv run --project backend --frozen python tools/unreal/live_demo.py --duration 50 --verify-controls`，检查临时关店、暂停、撤销、单步、两倍速继续与时间线，成功标记为 `TW_CONTROL_CHECK_OK`。查看运行目录的 `Closed.png`、`History.png`、`Stepped.png` 和 `Timeline.png`。

在仓库根目录用 `make ue-snapshot UE_ARGS=--director-check` 进行编辑器离屏检查。模拟 UMG 鼠标输入，核对跟随、咖啡馆、自由镜头和离线只读。成功标记为 `TW_DESK_CHECK_OK`，运行目录包含 `Overview.png`、`Follow.png`、`Cafe.png`、`Workbench.png`。

更新 Win64 Development 游戏程序后运行 `uv run --project backend --frozen python tools/unreal/live_demo.py --duration 45 --verify-workbench`。在临时世界内自动点击工作台并提交咖啡馆关闭两步。用请求 ID 对照 `TW_ORDER_SENT`、`director.receipt` 和 `TW_ORDER_RESULT`，再以 `director.observed` 的帧 ID 对照 `live.acknowledged`，检查 `TW_WORKBENCH_CHECK_OK` 和 `Closed.png`。单独运行断线测试，避免故障注入干扰干预验证。

<details>
<summary>历史复验记录 · P3.1–P3.5 与跨工作树 Live</summary>

本机 P3.4 / P3.5 验收使用 Win64 Development 1920 × 1080，运行 ID 为 `1b7aab9e3b6c4905abbd179508f94dce`。第 1 步关闭咖啡馆，第 2 步暂停并撤销，推进到第 3 步仍暂停，第 4 步以 2 倍速继续，时间线显示 22 条公开事件。六条指令均收到受理回执，运行至第 6 步，无路线阻塞。此次干预记录没有可核实的居民反应，拒绝与离场证据另由后端测试覆盖。

修复暂停时倍速写入未刷新世界缓存后，复测 `9c9d31d86d9c42258511ef77ab5753f3` 到第 10 步。UE 收到倍速回执后 202 毫秒读到同一步的 2 倍速快照。该数值仅为本次测量。另一次启动在首条指令前触发骨骼渲染断言，见[冷启动验证](#win64-便携包和冷启动验证)。

本机 P3.3 复验记录：编辑器 1600 × 900 使用 `p33b`，完成 Alice → 街角咖啡馆 → Alice 的点击检查和离线只读检查。Win64 Development 1920 × 1080 使用 `ad563357238a44b5915a3a40f4ce834e`，第 1 步提交咖啡馆关闭两步，第 2 步确认地点已关闭。截图为运行目录的 `Closed.png`。本地更新了程序、快照与 Python 桥接，沿用已烘焙资源。

本机 P3.1 / P3.2 复验记录：编辑器 960 × 540 使用 `20261226T163325-033008Z`，1600 × 900 使用 `p3-desk02`。Win64 Development 1920 × 1080 导演截图为 `1a9d8473c06146c0bb49f75ea5d6c1b8`。这些是本地运行 ID，截图不入库。自动化调用 UMG 事件处理器，实体鼠标、触控和不同系统缩放比例仍需单独验收。

跨工作树 Live 验收使用 UE `2667ce7` 和后端 `fc5903d`，本机运行 ID 为 `77f8aa13bf8440f4b7668672e5549d14`。执行 `uv run --project backend --frozen python tools/unreal/live_demo.py --backend-root ../TrumanWorld-Agent/backend --duration 26 --verify-reconnect`。六名居民、七处地点正常加载，模拟两次 503 后从断线恢复，确认重发快照，自动镜头从日常活动切到对话，结束于 tick 3，无路线阻塞。此检查使用临时 SQLite 和启发式后端，不覆盖跨日转述的完整画面。

</details>

## 本机性能对照

### P2 多档负载与联调

```powershell
foreach ($count in 6,48,120) {
    uv run --project backend --no-sync python tools/unreal/town_benchmark.py --view Island --residents $count
    if ($LASTEXITCODE) { throw "基准失败 $count" }
}
uv run --project backend --no-sync python tools/unreal/verify_rooms.py
uv run --project backend --no-sync python tools/unreal/verify_rooms.py --handoff
$backend = '../TrumanWorld-Agent/backend'
uv run --project $backend --no-sync python tools/unreal/live_demo.py --backend-root $backend --duration 120 --verify-reconnect
```

只对可信的本地工作树使用 `--backend-root`。省略该参数时用当前仓库后端。联调脚本校验加载来源，使用临时 SQLite 和离线决策，模拟两次 503。检查断开、恢复与同请求号的 UE 消费确认。延长 `--duration` 可做持续运行检查，保留 events.jsonl 和 packaged.log。

压力样例复用六套居民骨架与动画，按道路两侧分布，额外居民仅参与渲染。town.json 中 build_ms 为 UE 构建世界的耗时，lod_tiers 依次为近、中、远三档居民数。每次对照应固定机位、分辨率和显卡。纹理内存不等于进程总显存。

| 日志 | 核对内容 |
|---|---|
| `TW_PCG_BLOCK`、`TW_PCG_STREETS` | 后街地块、铺装、花带数和布局散列 |
| `TW_INTERIOR_LAYOUT`、`TW_ROOM_DETAIL` | 房宽、可达槽位、候位点和装饰组件注册数量。切出后保留房间资产引用、工位和可交互物 |
| `TW_TOWN_LOAD`、`TW_RESIDENT_BUDGET` | 角色资源路径数、镜头距离分档。近景逐帧更新，中景约 30 Hz，远景约 10 Hz，48 人起远景关闭动态投影 |
| `TW_TOWN_HEALTH` | 约每 10 秒记录进程驻留内存、纹理内存与角色资源路径数，检查预热后的长期趋势 |

#### P2 实测

RTX 4060 Laptop GPU，D3D12 SM5，UE 5.9 独立游戏进程，Island 日间固定镜头 1920 × 1080。每档预热 240 帧，采样 360 帧，所有居民均处于远景档。各档复用 12 条角色资源路径，纹理内存中位数均为 373.75 MiB。

| 居民 | 帧时间中位数 / P95（ms） | GPU 中位数 / P95（ms） | 绘制调用中位数 | 运行 ID |
|---:|---:|---:|---:|---|
| 6 | 7.76 / 9.83 | 7.31 / 8.61 | 816 | `20261226T135643-170255Z` |
| 48 | 8.00 / 10.00 | 7.51 / 8.84 | 1,277 | `20261226T135729-665324Z` |
| 120 | 8.34 / 10.88 | 7.79 / 8.95 | 2,140 | `20261226T135812-217278Z` |

首次 120 人采样 `20261226T133208-721446Z` 为 10.78 / 19.68 ms，绘制调用中位数 3,953。复测前调整了密集远景投影并重新导入材质。单次对照无法分离各自贡献，也不能推算 120 人实时仿真的开销。

#### 本机 Win64 验收记录

- UE 5.9 完整检查 `20261226T133727-189365Z` 通过 5 项引擎测试，两次回放最终状态一致。首次导入失败的日志保留在 `20261226T133251-531845Z`。基础导入需运行渲染器编译海面，Demo 增量导入仍使用 NullRHI。
- 六房间并发 `2c707cd71ad64c868064f551f9700c58` 检查到每间 5 个候位点、无阻塞，切镜恢复咖啡馆 84 个和办公室 91 个装饰组件。60 秒脚本 `b4a325bbc9c94e1ba7c18e4f7bb34ad9` 完成 23 个节点，验证门口过渡与杯子归还。
- 办公室三次独立启动 `fe991af4775a4512b3abcd79ec401ec4`、`ac116729fac74420b1884b2963ff7d82`、`21ab5684fbbf40fb86e682e7dc407185` 均出图，未复现 Morph 断言。开发包仍记录引擎 CsvProfilerToolset 注册警告。
- 在本机中文带空格的临时用户目录中安装约 1.57 GiB，限制 PATH 后用随包 Python 和游戏程序成功截取商场。目标机仍需复测。
- 跨工作树联调 `a49777c4c6e24361925ae05d5889204f` 用 6 人离线决策运行 120 秒，恢复后确认请求号，结束于 tick 11，无未解决阻塞。后端工作树在联调期间有未提交修改，结果只覆盖当次加载的代码。末次采样纹理内存 776.3 MiB，仍高于预热期，需延长观察。

### 历次六人基线

<details>
<summary>展开编辑器历史数据和运行目录</summary>

使用 RTX 4060 Laptop GPU、D3D12 SM5，在 UE 编辑器的独立游戏进程中运行 `uv run --project backend --no-sync python tools/unreal/town_benchmark.py --view Island`。同一日间机位、1920 × 1080、六人、360 个采样帧。表中三次采样均通过海面颜色检查。重编水面材质后若首轮仍显示灰色，等待着色器编译完成后复测，保留失败截图。数据覆盖整批场景和光照变化，无法单独归因到某个资产。

| 指标 | 升级前 | 60 件模型导入后 | 角色、室内与光照调整后 |
|---|---:|---:|---:|
| 帧时间中位数 / P95 | 7.02 / 8.44 ms | 7.51 / 8.94 ms | 7.65 / 10.22 ms |
| GPU 中位数 / P95 | 6.61 / 7.74 ms | 7.11 / 8.25 ms | 7.22 / 8.47 ms |
| 每帧绘制调用中位数 | 595 | 806 | 806 |
| 图元中位数 | 1,343,426 | 2,176,694 | 2,176,694 |
| 纹理内存中位数 | 338.39 MiB | 373.75 MiB | 373.75 MiB |

手势、分区灯光和远海波纹调整后的同机位复测见 `20261226T093954-410464Z`。帧时间中位数 / P95 为 7.44 / 9.62 ms，GPU 为 7.10 / 8.35 ms，绘制调用中位数 808，图元中位数 2,176,914，纹理内存 373.75 MiB。单次采样有波动。

原始记录位于本机 `Saved/Automation/runs` 下的 `20261226T073014-606340Z`、`20261226T085535-230000Z` 和 `20261226T091950-818147Z`。每个目录均含 `town.json`、`baseline.csv` 和 `baseline.png`。这些数字不能外推到更多居民、其他机器或打包版的所有机位。

</details>

## Win64 测试包验收

- 2026-12-26，最终包的离线场景和 Live 清单均核对过 60 件新模型，另复用 5 件咖啡馆道具。打包进程的 23 幕加速播放完整结束，输出 900 帧，预览为 1280 × 720、30 fps、30 秒、无声。默认时长另用 1920 × 1080 离屏验收。UE 日志显示从 TW_DIRECTOR_READY 到 TW_DEMO_DONE 共 600.204 秒，23 幕全部执行。
- 本机打包版证据已归档到 `build/automation/TrumanWorldUE/Saved/Automation/runs`。脚本目录为 `20261226T094356-144816Z`，正常速度记录在 realtime-1f5b7eb96ccf46a2b6bd6957d628b56b/engine.log。六名居民分别拟合握杯和持手机姿势，按道具骨骼的缩放混合手指旋转。口型加入停顿，尚无逐指碰撞或音素同步。未在其他机器进行冷启动安装测试。
- 隔离 SQLite 和 heuristic 后端下，Live 导演测试 `36cf7fae96bb4e9794b6f131a075d5c5` 在 tick 45 选中咖啡馆停电，tick 51 复电后切换到 Bob 的对话。测试结束后暂停请求遭遇 SQLite 写锁。对临时库做完整性检查并启用 WAL 后，固定机位测试 `0fbf8a8f97c245afb2c95536344ca3c4` 在 tick 60 关闭店内三盏灯，tick 66 恢复。项目默认数据库配置不变。

- 打包版对照正午、傍晚和夜间全岛以及早上海岸。夜间同机位对比左上方远海，亮度标准差从 12.68 降至 6.51，仍可见部分周期性波纹。按固定机位比较时注意区分局部照明和环境光。

- 新版的公寓、办公室、住宅和咖啡馆均通过打包版停复电检查。公寓使用自动运行，其余三处使用手动 tick。公寓测试后，SQLite 在自动运行暂停时再次发生写锁冲突。调度器现为 SQLite 正在执行的回调保留最多 0.5 秒收尾时间，超时通过外层任务取消。隔离服务连续八次恢复和暂停通过，期间 tick 从 100 推进到 118。

### 连续互动验收

Win64 的六组固定输入分别验证住宅厨房、公寓沙发、咖啡馆窗边、办公室打印机、医院候诊椅和商场收银台。每组都需看到 `TW_ROOM_ROUTE`、`TW_OCCUPIED`、`TW_LIVE_DONE`。咖啡馆两人指定同一座位时，第二人应转入候位点，日志只出现一次 `prop=cup`。办公室另查 `prop=sheet`。本机录像 `dist/UE-Demo/Residents.mp4` 取自六次离屏验收，使用加速播放，不能用它评估实际步速或自主决策。

自动导演优先跟随正在使用已分配资源的居民。室外近景按静态网格包围盒检查五个候选角度，排查时查 `TW_CAMERA_ANGLE`。切房后按 `view` 和 `agent_id` 核对占位，只切镜头不应释放仍在使用的工位。中断拿杯、打印或结账后查 `TW_RETURN`。首帧位置异常查 `TW_POSITION_DRIFT`。

在仓库根运行下列两项验收，需本机已生成同版本 Win64 演示包。

```powershell
uv run --project backend --no-sync python tools/unreal/live_demo.py --duration 30 --verify-reconnect
uv run --project backend --no-sync python tools/unreal/verify_rooms.py
```

第一项在隔离演示服务器的第二、三次世界查询返回 503，要求客户端显示断线、恢复并确认重发快照。第二项同时占用六处室内工位，中断窗边互动，再让居民走到办公室。第三项检查柜台排队、递杯中断、替换订单及换班后防重播。后两项使用固定输入。

本机回归记录按运行 ID 查找，开发目录见下文。

| 运行 ID | 模式 | 实际结果 |
|---|---|---|
| `e34c5c404d2b482eb3b9f55d87c338a1` | 自主运行与断线恢复，150 秒 | 第 17 步正常退出，四处室内常驻。两人用杯，主角到达办公室工位，路线阻塞为零 |
| `2c3706d1373f49cdbb8443b3b85063b7` | 六房间固定输入 | 六个房间同时占位，窗边换事件后归还杯子。居民经 18 段路线到达办公室书桌，镜头切到办公室 |
| `3c74a271f5784fb39963e65173292308` | 60 秒离线编排 | 23 幕完成，过门和咖啡杯交互标记齐全 |

Win64 本地启发式运行 `b5c9da0dca0b46dab21e9b1bb46cf8aa` 持续 155 秒，到第 18 步正常退出。住宅两人入座，公寓三人离场，咖啡馆两人分别使用窗边和中间座位的杯子。主角随后抵达办公室外并进入 `Perform / work`。本轮自动镜头没有跟进办公室，打印机出纸由上面的独立固定机位验证。

本轮加速回放 `20261226T100640-861710Z` 完成 23 幕、900 帧。日志含三次 `TW_DOOR_WALK` 以及依次出现的 `TW_CUP` 四个状态。上文 600 秒记录属于加入过门和取杯之前的版本。取杯动作使用手臂逆向运动学和手腕变换，杯子保持同一个组件。坐姿和手指按这套人物与桌椅校准，未实现任意物品的物理抓取。

自主模式下，narrative_world 的本地启发式策略会根据两人所在位置、上一句发言和当前对方选择回应。家中散步邀请得到明确回应后，双方可提交移动意图，出发和到达按同一 movement_id 核对。此例使用有限的对白规则，导演提示优先。其他居民和事件仍会影响结果。执行 `make backend-test PYTEST_ARGS=tests/api/test_live_story.py`，可单独验证无需手动指定动作的对话和出行。

## 开发缓存与录制归档

Windows 下先运行 `make doctor` 或 `make install`，后续 Make 命令使用仓库内的临时目录。仅在绕过 Make 手动开启编辑器时，需要在 PowerShell 执行 `. ./scripts/dev-env.ps1`。环境变量只在当前进程及其子进程生效。要直接启动编辑器，请从这个终端运行 UnrealEditor。通过资源管理器或 Epic Launcher 启动的编辑器不会继承这里的设置。

| 目录 | 用途 |
|---|---|
| `build/automation/TrumanWorldUE/Saved/Automation/runs/<ID>` | 源码脚本和仓库内 Win64 演示包的截图、逐帧录制、场景和日志 |
| `build/temp/` | TEMP、TMP、TMPDIR 和 Live 临时世界。安装验收用独立临时子目录，结束后回收 |
| `build/zen/` | UE 本地 Zen 数据。不要拆删 cas、索引或正在使用的缓存 |
| `build/downloads/` | 手动下载或导入模型的中转目录。付费源文件先归档到持久存储 |
| `dist/` | 发布包、已验收视频 |

源码启动器与仓库内 `dist/UE-Demo/Windows` 默认使用项目路径。可用绝对路径 `TRUMANWORLD_UE_USER_DIR` 指定其他用户目录。独立发行包在普通用户环境中沿用 `%LOCALAPPDATA%\TrumanWorldUE`。编辑器自动化证据仍在 `unreal/TrumanWorldUE/Saved/Automation`。已有共享 Zen 库不自动删除。若本机有显式 Zen 覆盖设置，以启动日志为准。

录制时记录运行 ID。合成后检查视频能否解码、时长及首尾画面，确认不需要重剪或已归档后，只回收该次的 `Frame*.png`、`Motion*.png`。保留关键截图、JSON 和日志。未归档的原始帧不能随整个 build 目录清空。

### 查看和清理缓存

在仓库根目录执行。先结束相关测试和录制。统计按文件逻辑大小相加，硬链接和磁盘压缩会影响实际可释放空间。

```powershell
make cache-status
make cache-prune CACHE_DAYS=14
make cache-prune CACHE_DAYS=14 APPLY=1
```

前两条只读。第三条重新扫描并删除符合条件的文件。保留天数按修改时间计算，默认为 14 天，至少 1 天。可回收范围仅包括根目录和 backend 下的 pytest、Ruff 缓存，`tmp/root-caches` 中的同类缓存，`logs/dev_*.log` 和 `build/temp` 直属的 `.log`、`.tmp` 文件。`make logs-prune` 预览超过 7 天的开发日志，添加 `APPLY=1` 执行。

按时间清理不会触碰模型下载、安装副本、Zen、UE 截图和录制帧。不会遍历 C 盘用户目录。遇到链接不跟随，文件在扫描后变化时停止删除。

### 合成和回收单次录制

需要 PATH 中的 ffmpeg（支持 libx264）和 ffprobe。使用录制时的实际帧率。下面的运行 ID 需替换为自己的目录名。

```powershell
make ue-encode RUN_ID=<运行ID> SOURCE=packaged SERIES=Frame FPS=30
make ue-encode RUN_ID=<运行ID> SOURCE=editor SERIES=Motion FPS=30 APPLY=1
```

两个例子分别处理打包版和编辑器中的不同录制。输出为 `dist/recordings/<来源>-<运行 ID>-<序列>.mp4`，同名文件不会覆盖。工具检查序列从 0000 连续编号，再完整解码成片，核对帧数和时长。默认保留原帧。只有本次合成指定 `--remove-frames` 且验证通过才回收选中的序列。需要人工检查画面或以后重剪时，请保留原帧。工具不会依据旧 MP4 的时长反推并删除历史帧。

## 排查顺序

使用 Python 启动器时，先看末行的 `routes_ok` 和 `unresolved_routes`。若有阻塞，按 `line` 回查原始日志，`leg` 标记室内外路段，`start`、`goal` 和障碍边界使用 UE 世界坐标，单位为厘米。可按[自动化日志说明](../engineering/UNREAL_AUTOMATION.md)关联后端请求。双击离线脚本不会生成这份摘要。

1. 开发命令查看 `$out/runs/<运行 ID>/events.jsonl`。打包后的 Python 启动器会打印实际运行目录，查看其中的 `events.jsonl` 和 `packaged.log`。双击 StartDemo.cmd 绕过 Python 日志采集。
2. 导入中断时先查 `demo-<批次>.log` 的首个错误。若为内存不足，关闭其他 UE 实例，确认系统提交空间充足，再执行 `import --demo-only`。重复失败时用 `--names` 只选择一个 ID。
3. 室内异常查看 `TW_INTERIOR_READY`、`TW_SLOT_BLOCKED`。编排中断定位最后一条 `TW_DEMO_CUE` 与 `TW_DEMO_FAILED`，核对该角色动作、地点和槽位。Live 连接先确认运行 UUID、地图版本和后端时间步是否变化，再查看 `TW_LIVE_APPLIED`。
