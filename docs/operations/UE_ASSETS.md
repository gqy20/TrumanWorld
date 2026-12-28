# UE 小镇资产重建

[开发与验收](TOWN_DEMO.md) · [模型来源与导入边界](../engineering/UNREAL_AUTOMATION.md#模型来源与导入边界)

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

导入后继续[步骤 5–7：检查室内外、连接 Live、打包](TOWN_DEMO.md#5-查看全镇和六处室内)。
