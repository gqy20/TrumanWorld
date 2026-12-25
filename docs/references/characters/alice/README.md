# Alice · Corner Cafe 咖啡师

依据 [外观设定](../../../../scenarios/narrative_world/agents/alice/appearance.yml) 和 [角色档案](../../../../scenarios/narrative_world/agents/alice/agent.yml) 设计。使用内置 imagegen。概念图中的年龄仅用于视觉探索，不改变仿真档案。

| [A 风格化](A-stylized.png) | [B 半写实](B-semi-realistic.png) | [C 微缩小镇 · 选定](C-miniature.png) |
|---|---|---|
| ![A](A-stylized.png) | ![B](B-semi-realistic.png) | ![C](C-miniature.png) |

## 建模参考

| 正面 | 角色左侧 | 背面 | 角色右侧 |
|---|---|---|---|
| ![front](C-views/front.png) | ![left](C-views/left.png) | ![back](C-views/back.png) | ![right](C-views/right.png) |

以正面为准。左腰的毛巾在正面画面右边、背面画面左边。侧面图按角色自身左右命名。建模时保留手臂与围裙之间的空隙，检查马尾与后背、毛巾与手、围裙与大腿之间的粘连。两侧马尾末端和手指高度略有差异。坐姿验收需要检查围裙下摆与膝盖，现有角色的骨骼比例不能直接套用。

## 首个 3D 样板

国内 Studio 任务 `f42cfb7a-feb2-4d6d-a04b-5676a7d6925d`。H3.5 超清几何、目标 10 万面、2K PBR，实测 99,002 个三角面。生成 60 积分，UE5 Mannequin 人形绑骨 20 积分。原始模型和带骨骼模型分别保存为本机 `unreal/TrumanWorldUE/Saved/Automation/Alice-C/` 下的 `Alice.glb` 和 `Alice-UE5.glb`。二进制文件未纳入版本库。

在项目根目录执行以下命令复验。需要已下载的带骨骼模型、已有 UE 角色清单和本地咖啡馆 LOD。脚本按此样板的骨架结构和朝向编写，其他导出版本需复核。保留默认角色，只有显式传入 `--alice-sample` 才使用新版。

```powershell
$u = (Resolve-Path unreal/TrumanWorldUE).Path
& "$env:USERPROFILE/.local/bin/blender-5.2.0-windows-x64/blender.exe" -b --python-exit-code 1 -P scripts/assets/blender/retarget_alice.py -- "$u/Saved/Automation/Alice-C"
& "$env:UE_ROOT/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$u/TrumanWorldUE.uproject" -unattended -nop4 -NullRHI -run=pythonscript "-script=$u/Content/Python/import_characters.py" -TWAliceSample
uv run --project backend --no-sync python tools/unreal/ue.py live --alice-sample --lod-run $lod --run-id $runId --duration 20 --film
```

运行前设置 UE_ROOT、lod 和 runId。Blender 将 66 根人体骨骼、两根道具骨骼、18 段动作和六个表情写入 `Alice-C/optimized/` 下的工程及 GLB，保留原始样板。GLB 仅含 LOD0，UE 导入后生成其余层级。下表包含道具。

| 层级 | 实测三角面 | UE 屏幕尺寸阈值 |
| --- | ---: | ---: |
| LOD0 | 44,408 | 默认 |
| LOD1 | 19,982 | 0.42 |
| LOD2 | 7,992 | 0.21 |
| LOD3 | 4,440 | 0.09 |

本机如保留原版 `Alice-C/imported.json` 及其 UE 资产，可把上面导入命令的脚本换为 `alice_review.py`，创建 `/Game/Generated/Automation/Previews/AliceLODReview`。从左至右为原版及强制显示的 LOD0 至 LOD3。此视图用于放大检查减面损失，实际切换需在正常镜头距离下验收。

六个表情的默认权重为零。实时模式下 Blink 随时间触发，talk 驱动 Smile 和 Speak，think、surprised、queue 分别驱动 Doubt、Surprise、Frown。排队皱眉是预览映射。说话未同步音素，转头按动作播放，未跟踪真实对话对象。

drink 和 phone 使用 Blender 双段手臂 IK 烘焙关键帧，手腕目标误差断言小于 3 毫米。道具随右手运动，通过缩放切换显隐。角色现有六个材质槽，批量使用前需测量绘制开销。未实现从场景道具实时取放。可用 `--film --portrait` 近景验收，详见 [UE 自动化](../../../engineering/UNREAL_AUTOMATION.md)。

## 生成提示词

### A-stylized

Original production 3D game character design for Alice, a 28-year-old female barista at Corner Cafe in a sunny coastal town. Single full body figure in portrait 2:3 composition, standing relaxed symmetrical low A pose, arms slightly away from sides, hands empty, feet hip width apart, viewed almost frontally with body turned 15 degrees toward viewer's left and head looking toward camera. Eye level 85mm studio portrait, entire silhouette including shoes and hair in frame with 5% margins. Plain warm light gray seamless backdrop and soft contact shadow, broad softbox from upper left, gentle right rim. She is observant, capable, has a warm knowing closed-mouth half smile, warm medium honey brown skin, subtle freckles on cheeks, brown eyes, dark expressive brows, deep espresso brown hair swept back in a neat mid-high ponytail with a cream tie and a loose curved forelock. No glasses. Specific consistent costume: muted sage-green cotton collared overshirt with sleeves neatly rolled to elbows, ivory crew neck tee, dark forest green canvas bib apron terminating at mid thigh with rounded corners, caramel leather neck straps fixed by two brass rivets, large stitched divided front pocket, short ivory towel tucked into her right waist, tapered charcoal trousers cuffed at ankles, off-white low top lace-up sneakers with tan rubber soles. Tactile fabric folds, readable silhouette, distinct seams. No text, logos, props, scenery, accessories in hands, labels, inset or secondary figure. Fully rendered dimensional 3D. A. Premium stylized 3D feature animation art direction, six heads tall, graceful adult proportions, softly sculpted cheeks, lively slightly enlarged almond eyes, appealing simplified facial planes, graphic grouped hair locks, hand-crafted painterly PBR materials with soft gradients, beautiful subsurface skin, elegantly simplified hands with five fingers.

### B-semi-realistic

Original production 3D game character design for Alice, a 28-year-old female barista at Corner Cafe in a sunny coastal town. Single full body figure in portrait 2:3 composition, standing relaxed symmetrical low A pose, arms slightly away from sides, hands empty, feet hip width apart, viewed almost frontally with body turned 15 degrees toward viewer's left and head looking toward camera. Eye level 85mm studio portrait, entire silhouette including shoes and hair in frame with 5% margins. Plain warm light gray seamless backdrop and soft contact shadow, broad softbox from upper left, gentle right rim. She is observant, capable, has a warm knowing closed-mouth half smile, warm medium honey brown skin, subtle freckles on cheeks, brown eyes, dark expressive brows, deep espresso brown hair swept back in a neat mid-high ponytail with a cream tie and a loose curved forelock. No glasses. Specific consistent costume: muted sage-green cotton collared overshirt with sleeves neatly rolled to elbows, ivory crew neck tee, dark forest green canvas bib apron terminating at mid thigh with rounded corners, caramel leather neck straps fixed by two brass rivets, large stitched divided front pocket, short ivory towel tucked into her right waist, tapered charcoal trousers cuffed at ankles, off-white low top lace-up sneakers with tan rubber soles. Tactile fabric folds, readable silhouette, distinct seams. No text, logos, props, scenery, accessories in hands, labels, inset or secondary figure. Fully rendered dimensional 3D. B. Semi-realistic modern life simulation game art direction. Anatomically believable adult proportions 7.5 heads tall, realistic sized eyes, natural mature oval face, individual hair strands, fine pores, highly detailed woven textiles and believable tailoring. Premium realtime 3D character, realistic but clearly rendered.

### C-miniature

Original production 3D game character design for Alice, a 28-year-old female barista at Corner Cafe in a sunny coastal town. Single full body figure in portrait 2:3 composition, standing relaxed symmetrical low A pose, arms slightly away from sides, hands empty, feet hip width apart, viewed almost frontally with body turned 15 degrees toward viewer's left and head looking toward camera. Eye level 85mm studio portrait, entire silhouette including shoes and hair in frame with 5% margins. Plain warm light gray seamless backdrop and soft contact shadow, broad softbox from upper left, gentle right rim. She is observant, capable, has a warm knowing closed-mouth half smile, warm medium honey brown skin, subtle freckles on cheeks, brown eyes, dark expressive brows, deep espresso brown hair swept back in a neat mid-high ponytail with a cream tie and a loose curved forelock. No glasses. Specific consistent costume: muted sage-green cotton collared overshirt with sleeves neatly rolled to elbows, ivory crew neck tee, dark forest green canvas bib apron terminating at mid thigh with rounded corners, caramel leather neck straps fixed by two brass rivets, large stitched divided front pocket, short ivory towel tucked into her right waist, tapered charcoal trousers cuffed at ankles, off-white low top lace-up sneakers with tan rubber soles. Tactile fabric folds, readable silhouette, distinct seams. No text, logos, props, scenery, accessories in hands, labels, inset or secondary figure. Fully rendered dimensional 3D. C. Charming miniature town diorama 3D collectible figure, strongly stylized 3.8 heads tall, recognizably adult barista, large rounded sculpted head, soft compact body, chunky sneakers, simple shiny dark button eyes with sculpted brows, simplified graphic hair masses, matte hand painted resin finish and tactile miniature fabric, expressive iconic silhouette.

正面以 C 为参考。其余三张依次使用正面与 C 作为参考输入。

### front

Repose the provided miniature adult barista Alice into a production-ready orthographic full-body FRONT model reference, one figure only. EXACT same face, proportions, head to body ratio, hair, warm medium brown skin, freckles, charming dark eyes, tiny smile, espresso swoop and high ponytail with ivory scrunchie, sage rolled sleeve overshirt, cream crew tee, dark green short apron with brass rivets and one front pocket, towel tucked on HER LEFT HIP (viewer RIGHT), charcoal cuffed trousers, ivory lace-up shoes. Preserve her chunky miniature styling and detailed cloth finish. Turn her entire head, gaze, chest, hips, knees and toes to point straight at the viewer, absolute bilateral alignment, no three-quarter angle, no tilt. Neutral rigging A-pose: straight symmetrical arms extended outward 35 degrees from vertical, fingers relaxed straight slightly separated, distinct thumbs, visible clear air between hands and waist, legs straight slightly apart both soles level. Camera exactly level at waist height, parallel projection no foreshortening. Flat neutral near-white background, neutral soft even illumination, no floor or cast shadow. Center with 5% vertical margin above hair and below soles in portrait 2:3 frame. No labels, no text, no additional items.

### left

Rotate the entire 3D model in the FIRST image on a turntable keeping her absolutely identical, same exact full-body proportions, same height in frame, same A pose, same lens, same vertical alignment, warm skin, same lighting and plain white background. SECOND image is identity reference only. Single orthographic view, no ground shadow, text or border. Espresso high ponytail falls in grouped wavy locks down center of back ending at shoulder blades. Sage shirt tucked into charcoal cuffed pants, green apron ties in small bow at center back waist, tan leather neck loop under collar, ivory towel on HER LEFT HIP ONLY, cream sneakers with tan soles. Keep the pose fixed, do not move arms relative to body. Portrait 2:3, top of hair and shoe soles visible. EXACT LEFT SIDE PROFILE, nose and both toes pointing to image LEFT, camera sees her left ear and the towel on visible hip under the arm. One eye only. Arms and legs overlap in true profile, near hand reaches mid thigh.

### back

Rotate the entire 3D model in the FIRST image on a turntable keeping her absolutely identical, same exact full-body proportions, same height in frame, same A pose, same lens, same vertical alignment, warm skin, same lighting and plain white background. SECOND image is identity reference only. Single orthographic view, no ground shadow, text or border. Espresso high ponytail falls in grouped wavy locks down center of back ending at shoulder blades. Sage shirt tucked into charcoal cuffed pants, green apron ties in small bow at center back waist, tan leather neck loop under collar, ivory towel on HER LEFT HIP ONLY, cream sneakers with tan soles. Keep the pose fixed, do not move arms relative to body. Portrait 2:3, top of hair and shoe soles visible. EXACT REAR VIEW 180 degrees, camera centered behind her. No face visible, back of ponytail and shirt, no apron bib behind. Towel on image LEFT. Arms extended 35 degrees away from body as in front.

### right

Rotate the entire 3D model in the FIRST image on a turntable keeping her absolutely identical, same exact full-body proportions, same height in frame, same A pose, same lens, same vertical alignment, warm skin, same lighting and plain white background. SECOND image is identity reference only. Single orthographic view, no ground shadow, text or border. Espresso high ponytail falls in grouped wavy locks down center of back ending at shoulder blades. Sage shirt tucked into charcoal cuffed pants, green apron ties in small bow at center back waist, tan leather neck loop under collar, ivory towel on HER LEFT HIP ONLY, cream sneakers with tan soles. Keep the pose fixed, do not move arms relative to body. Portrait 2:3, top of hair and shoe soles visible. EXACT RIGHT SIDE PROFILE, nose and both toes pointing to image RIGHT, camera sees her right ear. The towel is hidden on the opposite side, NO towel visible. One eye only. Arms and legs overlap in true profile, near hand reaches mid thigh.
