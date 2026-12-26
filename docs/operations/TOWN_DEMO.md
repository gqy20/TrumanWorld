# 海滨小镇 Demo 操作指南

## 已有 Windows 包

保留整个 `dist/UE-Demo/Windows/` 目录，两个入口都依赖旁边的 `scene.json`、程序和资源包。离线演示无需启动后端。

| 想看什么 | 入口 | 数据来源 |
| --- | --- | --- |
| 从清晨到夜晚的一天 | 双击 `StartDemo.cmd` | 本地快照和 23 幕编排，默认 600 秒。画面标注 `SCRIPTED DEMO` |
| 自由查看街景、人物和室内 | 双击 `Director.cmd` | 同一份快照，画面标注 `SNAPSHOT`。居民不会随仿真推进 |
| 观察真实运行中的居民和干预结果 | 在仓库执行第 7 步的 `launch --run-id … --director` | Python 桥接程序读取后端世界状态。需要同版本的地图和 `bridge.json` |

编排演示按时间表切换场景、人物位置和动作，展示 06:00 至 23:00。演示没有调用智能体推理或写入仿真。手动机位用于取景，导演控制台用于向后端发起干预。两者独立运行。

### 键盘

先单击游戏窗口取得焦点。数字键用主键区。

| 按键 | 效果 |
| --- | --- |
| `1` / `2` | 全岛 / 自由镜头。自由镜头用 `WASD` 平移，`Q` 降低、`E` 升高，方向键旋转 |
| `3` / `4` / `5` | 跟拍 / 肖像 / 对话。对话机位尝试纳入附近另一名居民 |
| `6` / `7` / `8` | 室内剖面 / 咖啡馆街景 / 活动跟踪。活动跟踪适合 Live 中的动作变化 |
| `Tab` | 轮换当前居民并转入跟拍，左上角显示角色标识、动作和机位 |
| `Ctrl+1` 至 `Ctrl+4` | 依次查看住宅、公寓、咖啡馆和办公室 |
| `Ctrl+E` / `Ctrl+0` | 开关当前室内的门 / 返回室外。每处门的状态独立 |
| `F9` / `F10` | 切换阴天 / 将画面时刻往后调 3 小时。不会改变后端时间 |
| 空格 | 暂停或继续编排与角色动作，不暂停 Live |

编排会在下一幕重新指定演员和镜头，并持续更新光照。长时间观察某个细节请使用手动导演模式。室内为单间剖面，切换视图不指挥居民入座或进屋。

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
uv sync --project backend
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend assets:world
Invoke-TownTool tools/unreal/ue.py doctor
Invoke-TownTool tools/unreal/ue.py build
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
Invoke-TownTool tools/unreal/ue.py import
```

已有成功的 `lod` 运行及其 UE 资产时，可直接使用该运行 ID 复制清单。完整导入先生成基础场景，然后合并咖啡馆道具、分批导入 Demo，最终更新 `$out/models.json`。每批最多 4 件，独立启动 UE，避免纹理在同一进程中累积。

基础场景已就绪后，如新增两件模型，可只执行以下命令。若上次导入中断，省略第二条的 `--names A01 D01` 即可检查并补齐所有已减面的模型。

```powershell
Invoke-TownTool scripts/assets/blender/build_street_lods.py "$src/demo" --demo --names A01 D01
Invoke-TownTool tools/unreal/ue.py import --demo-only --names A01 D01
```

增量导入会核对原件、三档哈希、面数、UE 文件与 `$out/Demo/ue-lods.json`。同一工程请串行运行导入。临时缺少模型时部分装饰会省略或使用基础几何体，成功出图不能证明全部 60 项已到货。

### 4. 重建六名居民和动作

```powershell
Invoke-TownTool tools/unreal/ue.py characters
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

### 5. 查看全镇和四处室内

```powershell
foreach ($view in 'Island','Garden','Lane','Coast','Pier','Home','Flat','Cafe','Office') {
    Invoke-TownTool tools/unreal/ue.py snapshot --studio-cast --town-view $view
}
Invoke-TownTool tools/unreal/town_benchmark.py --view Island
```

每次截图独立保存到 `$out/runs/<运行 ID>/Snapshot.png`。检查门口、桌椅、人物比例、遮挡和海面。固定机位基线另存 `baseline.png`、`baseline.csv` 和 `town.json`，不能由单个机位推断整场帧率。

开发时可用一份新的全镇投影直接播放，无需等待打包。不要把截图命令用的 `-TWCapture` 带入播放进程。

```powershell
$result = @(Invoke-TownTool tools/unreal/ue.py snapshot --studio-cast)
$shot = ($result[0] | ConvertFrom-Json).run
& $editor "$u/TrumanWorldUE.uproject" /Engine/Maps/Entry -game -windowed -TWSnapshot "-TWEvidence=$shot" -TWDemo -TWDemoSeconds=60 -TWDemoExit
```

去掉 `-TWDemoSeconds=60` 恢复正常速度，去掉 `-TWDemoExit` 保留结束画面。手动取景时把最后三个演示参数换为 `-TWDirector`。

### 6. 连接 Live 并核对干预反馈

按[导演干预演示](DEMO_INTERVENTIONS.md)启动后端并新建 `narrative_world`。将返回的运行 UUID 填到另一终端的 `$runId`。暂停的运行需要在控制台启动或逐步推进。

```powershell
$runId = Read-Host '输入后端运行 UUID'
uv run --project backend --no-sync python tools/unreal/ue.py live --studio-cast --run-id $runId
```

桥接读取 `GET /api/runs/{id}/world`。控制台在世界信息面板的「导演干预」中操作，写保护启用时需先解锁。可选广场活动并邀请 Alice 和邻居，观察两人当前位置。也可以分别向咖啡馆发起 2 个时间步的关店或停电，核对事件和动作拒绝原因。

`queued` 表示后端收到请求。是否到场、是否执行和结果是否成功要看后续世界状态及干预明细。邀请不保证两人交谈，停电规则不会自动关闭 UE 灯光。Live 的位置和动作由 Python 仿真决定，不能与编排同时运行。

### 7. 打包并验收

```powershell
Invoke-TownTool tools/unreal/package_demo.py build
Invoke-TownTool tools/unreal/package_demo.py launch --capture
Invoke-TownTool tools/unreal/package_demo.py launch --story 60 --verify-story
```

打包使用 Win64 Development，依赖动态加载的生成资产和引擎基础几何体。输出到 `dist/UE-Demo/Windows/`。当前 Shipping 配置不包含快照与 Live 入口。替换模型、修改场景或更新程序后需重新打包，单独替换 JSON 不会更新已烘焙的模型。

以下命令按需单独运行。默认包路径可用 `--package` 指向另一份完整的 Windows 目录。

```powershell
Invoke-TownTool tools/unreal/package_demo.py launch --story
Invoke-TownTool tools/unreal/package_demo.py launch --director --hour 18
Invoke-TownTool tools/unreal/package_demo.py launch --run-id $runId --director
Invoke-TownTool tools/unreal/package_demo.py launch --run-id $runId --duration 20
```

`--story` 默认播放 600 秒并自动退出，接受 1 至 3600 秒。加速仅用于检查流程，无法代表正常节奏和动作质量。`--verify-story` 离屏运行，检查 `TW_DEMO_DONE`。`--capture` 与 `--duration` 分别输出快照和 Live 截图。自定义 `--scene` 要传经投影的 `scene.json`，原始 API 世界响应应交给 `ue.py snapshot --fixture` 处理。

固定镜头可以用 `launch --view Cafe --hour 11 --capture` 单独出图。可选机位包括 Island、Coast、Pier、Lane、Garden、Home、Flat、Cafe 和 Office。固定镜头不与导演、脚本或 Live 混用。Live 面板显示模拟时间、tick 和运行状态，断线时显示 `DISCONNECTED`。

## 本机性能对照

使用 RTX 4060 Laptop GPU、D3D12 SM5，在 UE 编辑器的独立游戏进程中运行 `uv run --project backend --no-sync python tools/unreal/town_benchmark.py --view Island`。同一日间机位、1920 × 1080、六人、360 个采样帧。两次运行均通过海面颜色检查。数据覆盖整批场景和光照变化，无法单独归因到某个资产。

| 指标 | 升级前 | 60 件模型导入后 |
|---|---:|---:|
| 帧时间中位数 / P95 | 7.02 / 8.44 ms | 7.51 / 8.94 ms |
| GPU 中位数 / P95 | 6.61 / 7.74 ms | 7.11 / 8.25 ms |
| 每帧绘制调用中位数 | 595 | 806 |
| 图元中位数 | 1,343,426 | 2,176,694 |
| 纹理内存中位数 | 338.39 MiB | 373.75 MiB |

原始记录位于本机 `Saved/Automation/runs` 下的 `20261226T073014-606340Z` 与 `20261226T085535-230000Z`。每个目录均含 `town.json`、`baseline.csv` 和 `baseline.png`。这些数字不能外推到更多居民、其他机器或打包版的所有机位。

## Win64 测试包验收

- 2026-12-26，最终包的离线场景和 Live 清单均核对过 60 件新模型，另复用 5 件咖啡馆道具。打包进程的 23 幕加速播放完整结束，输出 900 帧，预览为 1280 × 720、30 fps、30 秒、无声。未按默认 600 秒全程计时验收。
- 打包版固定镜头覆盖正午全岛、夜间全岛、海岸和后街。隔离 SQLite 和 heuristic 后端的 24 秒 Live 测试，从 tick 32 接收到 43，六位居民保持在线。Live 取最新状态，启动期间跨过了 33、34 两个时步。
- 本机打包版证据位于 `%LOCALAPPDATA%\TrumanWorldUE\Saved\Automation\runs` 下。脚本目录为 `20261226T085819-519092Z`，Live 目录为 `2519cfe525c64ba99cd2daa2fef79c20`。未在其他机器进行冷启动安装测试。

## 排查顺序

1. 开发命令查看 `$out/runs/<运行 ID>/events.jsonl`。打包后的 Python 启动器会打印 `%LOCALAPPDATA%\TrumanWorldUE\Saved\Automation\runs\<运行 ID>`，查看其中的 `events.jsonl` 和 `packaged.log`。双击脚本绕过 Python 日志采集。
2. 导入中断时先查 `demo-<批次>.log` 的首个错误。若为内存不足，关闭其他 UE 实例，确认系统提交空间充足，再执行 `import --demo-only`。重复失败时用 `--names` 只选择一个 ID。
3. 室内异常查看 `TW_INTERIOR_READY`、`TW_SLOT_BLOCKED`。编排中断定位最后一条 `TW_DEMO_CUE` 与 `TW_DEMO_FAILED`，核对该角色动作、地点和槽位。Live 连接先确认运行 UUID、地图版本和后端时间步是否变化，再查看 `TW_LIVE_APPLIED`。
