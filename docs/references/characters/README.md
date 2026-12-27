# 微缩小镇 · 精制居民

以 [Alice C](alice/README.md) 的正面造型为风格参考，使用 imagegen 生成五张独立四视图。原图为 1536×1024，按左上、右上、左下、右下依次为正面、角色左侧、背面、角色右侧。国内 Studio 的四个槽位为正、左、右、背。导入时每格取中央 384×512，不缩放。导出选择 GLB、2K、导出骨骼。

| 角色与参考图 | 身高 | 原始三角面 | 原始骨骼 | 国内 Studio 任务 |
|---|---:|---:|---:|---|
| [Bob](bob/turnaround.png) | 176 cm | 99,394 | 64 | `8ad29ac4-57f4-4f85-98bc-98d6e36f3f9f` |
| [Lauren](neighbor/turnaround.png) | 166 cm | 99,840 | 66 | `e7ac95c2-1473-44e6-8c4e-d734e2bf11dd` |
| [Marlon](friend/turnaround.png) | 184 cm | 97,274 | 64 | `6921f0bc-817a-4397-a38c-fe4b173fc17a` |
| [Meryl](spouse/turnaround.png) | 172 cm | 99,764 | 66 | `b212edb1-29ec-46b2-9bbe-2fcdec849bac` |
| [Truman](truman/turnaround.png) | 180 cm | 99,150 | 65 | `98f50e4a-ab70-4ae8-84ab-988f9f4a6ec8` |

本批使用国内 Studio 会员，私有、H3.5 超清几何、目标 10 万面、PBR。每人建模 60 积分，UE5 Mannequin 人形绑定 20 积分。余额从 9,475 降至 9,075，五人共用 400 积分。未调用 CLI 的 API 账户。

## 普通常住居民

[Blender 成品预览](ordinary/preview.png) · [24 个 Studio 任务与原件哈希](ordinary/studio.json)逐一对应 `resident-01` 至 `resident-24`。本批每人一张正面 A 姿参考图，私有 H3.5 建模 60 积分，UE5 Mannequin 绑骨 20 积分，GLB 2K。4,215 → 2,295，共 1,920 积分。原始模型 95,032–99,882 个三角面，65 或 66 根骨骼。

将每人的绑定文件放在 `Saved/Automation/StudioCast/resident-NN/rig.glb`，使用下方相同的 Blender 命令。David 沿用核心角色的减面目标，Leo 和 Nina 也使用该目标以保留小腿轮廓。其余人物优先保留手指、脸部和 UV 接缝。成品含道具、18 段动作和 6 个表情。面部参数按各人贴图与深度估算，近景需另验。

导入普通居民时只运行 `import_characters.py`，用 `-TWTownResidents` 替换 `-TWStudioCast`。先导入六名核心居民。导入器复用已完成的角色，按编号写入 `StudioCast/ordinary.json`。编辑器 `--studio-cast` 和 Win64 构建均读取这份清单，未导入时继续使用角色的备用外观。

## 复验

在仓库根执行，先完成 [基础资产导入](../../engineering/UNREAL_AUTOMATION.md) 和 Alice C 的导入。下载的绑定模型放入 `Saved/Automation/StudioCast/<角色 ID>/rig.glb`，路径相对于 UE 工程。原始模型和优化工程只保存在本机，清理 Saved 前请备份。已有优化模型和 manifest 时可以跳过 Blender 步骤。

```powershell
$u = (Resolve-Path unreal/TrumanWorldUE).Path
$d = "$u/Saved/Automation/StudioCast"
foreach ($name in 'bob','neighbor','friend','spouse','truman') {
    & "$env:USERPROFILE/.local/bin/blender-5.2.0-windows-x64/blender.exe" -b --python-exit-code 1 -P scripts/assets/blender/retarget_alice.py -- "$d/$name"
    if ($LASTEXITCODE) { throw $name }
}
foreach ($script in 'import_characters','town_review') {
    & "$env:UE_ROOT/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$u/TrumanWorldUE.uproject" -unattended -nop4 -NullRHI -run=pythonscript "-script=$u/Content/Python/$script.py" -TWStudioCast
    if ($LASTEXITCODE) { throw $script }
}
uv run --project backend --no-sync python tools/unreal/ue.py snapshot --studio-cast
```

`--studio-cast` 也可用于 live。保留默认轻量版，不能和 `--alice-sample` 同用。精制版清单在五份模型均通过动作和 LOD 校验后写入。UE 的 `/Game/Generated/Automation/Previews/` 下提供 StudioResidents 全身对照和 StudioPortraitA、StudioPortraitB 两个近景。

## 限制

- Blender 按此次导出的脸部特征校准，重生成后需重新核对。每人新增两个道具骨骼，保留 18 段动作、6 个表情。44,408 面包含杯子和手机，其他 LOD 只在 UE 中生成。
- 预设名称相同也可能缺失扭转骨。Marlon 左手小指缺少三节独立指骨，不能单独控制。交互检查使用右手，尚未验证左手精细握持。
- 手持道具在动画内缩放切换，未实现真实桌面取放或语音同步。
