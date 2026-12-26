# 微缩小镇建筑与街景

## 正式地图取景

更新环境代码后需执行下方的 `build` 和 `import`，后者会生成新材质。住宅庭院、后街、滨水步道和沙滩与剧情建筑共用正式地图。用以下命令在同一快照上取景。

```powershell
foreach ($view in "Island", "Garden", "Coast", "Pier", "Lane") {
    uv run --project backend --no-sync python tools/unreal/ue.py snapshot --studio-cast --town-view $view
    if ($LASTEXITCODE) { throw "Snapshot failed for $view" }
}
```

`Island` 是全镇默认机位，另四个机位依次检查庭院、海岸、栈桥倒影和后街。已有模型且只需要刷新材质时，也可用 UE Python Commandlet 运行 `Content/Python/studio_preview.py -TWTownPalette`。室内剖面的 `--lod-run` 使用单独机位。

后街五栋建筑和两处市场摊位属于布景，不创建剧情地点。植被、草斑和礁石按固定规则分布。若修改叙事地图，复核后街、摊位与栈台的位置。

海面使用时间驱动的交叉波纹法线、向岸推进的泡沫和 ±2.4 cm 整体水位起伏。相机启用屏幕空间反射，屏幕外或被遮挡的物体无法完整倒映。没有流体碰撞或浮力。改变岛屿尺寸时，同步更新 `studio_preview.py` 中的岸线距离函数。

复用快照启动参数时加上 `-TWCapture -TWSequence -UseFixedTimeStep -FPS=30` 可在证据目录输出 150 帧 `Frame%03d.png`，替代单张 Snapshot.png。使用独立运行目录，避免覆盖已有证据。

## 地表与日照

[地表源图](../../../art/ground) 是五张 1024² sRGB 无缝贴图。两种草地每 5 米平铺一次，沥青、米色石材和陶色铺砖每 4 米平铺一次。材质用世界坐标 XY 采样，旋转或缩放道路实例不会拉伸纹理。米色石材也用于浅色沙滩，垂直立面不适合使用这种投影。

替换同名 PNG 后重新运行 `import` 或 `-TWTownPalette`，会重建生成目录下的 `M_Ground*` 材质。只更新 C++ 而未刷新材质时，旧项目会回退到纯色。复拍时检查导入日志中五条 `TW_GROUND_READY`，再对照庭院草斑、路口接缝和屋檐下的暗部。全镇使用暖色主光与冷色补光，四个机位沿用固定曝光。

## 建筑源文件

国内 Studio 私有模型使用 ImageGen 单图。导出 GLB 时选择 2K 和底部中心轴点，保留三张 PBR 贴图。六个新增任务各扣 60 分，合计 360 分。咖啡馆沿用先前 60 分的样板。

| 参考图 | 原始三角面 | 国内 Studio 任务 |
|---|---:|---|
| [cafe](cafe.png) | 95160 | [89d6a580-631e-4b4e-8fa6-78f1e224be49](https://studio.tripo3d.com/workspace/generate/89d6a580-631e-4b4e-8fa6-78f1e224be49) |
| [home](home.png) | 96848 | [f5585465-c7e1-4d82-abef-c6a544613589](https://studio.tripo3d.com/workspace/generate/f5585465-c7e1-4d82-abef-c6a544613589) |
| [mall](mall.png) | 95210 | [c03e4327-c603-4721-8c25-07cdb707c501](https://studio.tripo3d.com/workspace/generate/c03e4327-c603-4721-8c25-07cdb707c501) |
| [clinic](clinic.png) | 94986 | [c572a0c0-cb0b-4e50-a4f1-e765e722dc3f](https://studio.tripo3d.com/workspace/generate/c572a0c0-cb0b-4e50-a4f1-e765e722dc3f) |
| [clock](clock.png) | 97932 | [f4461b30-ebfc-4902-8221-f829860b8fff](https://studio.tripo3d.com/workspace/generate/f4461b30-ebfc-4902-8221-f829860b8fff) |
| [office](office.png) | 97112 | [72d6e19f-9de7-46a0-a7e7-42ed8c004e3c](https://studio.tripo3d.com/workspace/generate/72d6e19f-9de7-46a0-a7e7-42ed8c004e3c) |
| [apartment](apartment.png) | 99210 | [435d4f3b-728c-47e3-90fb-8e7dfe8a592a](https://studio.tripo3d.com/workspace/generate/435d4f3b-728c-47e3-90fb-8e7dfe8a592a) |

## 重建

在仓库根目录运行以下命令，沿用已有 UE 环境和居民资产。先确保 [源模型](../../../art/tripo/narrative_world/buildings) 已通过 Git LFS 完整检出。

```powershell
uv run --project backend --no-sync python scripts/assets/blender/build_street_lods.py art/tripo/narrative_world/buildings
uv run --project backend --no-sync python tools/unreal/ue.py build
uv run --project backend --no-sync python tools/unreal/ue.py import
uv run --project backend --no-sync python tools/unreal/ue.py generate
uv run --project backend --no-sync python tools/unreal/ue.py snapshot --studio-cast
```

Blender 从原始网格独立生成三档，目标上限为 32,000、12,000、4,000 面。每档都保留源纹理。UE 在屏幕尺寸 0.22 和 0.08 切换，检查结果见 `Saved/Automation/Buildings/ue-lods.json`。七栋就绪时，导入器在检查网格、UV、材质和面数后统一更新 `models.json`，供 snapshot、live、replay 和场景重建使用。未准备整套建筑时导入原有简模。精制居民开关只决定人物版本。

本批模型以 +X 为正面，UE 绕 Z 轴旋转 180°。替换源文件后要复查建筑朝向、入口和占地。门窗与招牌属于静态外观，咖啡馆剖面仍使用原有室内方案。


## 绿化和街道设施

国内 Studio 单图生成，2K GLB，底部中心轴点，每件 60 分。首批七件 420 分，海岸四件 240 分。[原始模型与扣费记录](../../../art/tripo/narrative_world/street) 按文件名关联任务 ID 和 SHA-256。下表面数为单个模型，不含场景中重复摆放的实例。

| ImageGen 参考图 | 原始 | LOD0 | LOD1 | LOD2 |
|---|---:|---:|---:|---:|
| [橡树](oak.png) | 96,402 | 12,000 | 4,800 | 1,600 |
| [花灌木](shrub.png) | 99,824 | 7,998 | 3,000 | 898 |
| [路灯](lamp.png) | 98,762 | 6,000 | 2,400 | 800 |
| [滨水长椅](bench.png) | 99,778 | 9,000 | 3,600 | 1,200 |
| [邮箱](mailbox.png) | 98,920 | 6,000 | 2,400 | 800 |
| [自行车](bike.png) | 99,684 | 22,000 | 11,000 | 5,000 |
| [汽车](car.png) | 95,274 | 24,000 | 10,000 | 3,500 |
| [海岸松](pine.png) | 97,452 | 14,000 | 5,200 | 1,600 |
| [花树](blossom.png) | 99,340 | 14,000 | 5,200 | 1,600 |
| [层岩礁石](reef.png) | 99,836 | 9,000 | 3,200 | 950 |
| [滨海花草](dunegrass.png) | 99,604 | 7,000 | 2,700 | 848 |

在上面的 import 步骤之前运行以下命令。替换源文件时同步核对 studio.json，避免错误关联任务。

```powershell
uv run --project backend --no-sync python scripts/assets/blender/build_street_lods.py art/tripo/narrative_world/street --props
```

UE 将三档模型挂接结果写入 `Saved/Automation/StreetProps/ue-lods.json`。七件齐备后启用街景，新增四件齐备后切换混合树带和海岸。旧清单仍可使用原有树带和花坛。用 `town_review.py -TWStudioCast` 生成 StudioStreet 和 Promenade 两个独立对照场景。装饰网格不参与寻路碰撞。
