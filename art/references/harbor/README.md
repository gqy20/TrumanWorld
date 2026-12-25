# 海湾路 · 咖啡馆道具选型

本组由内置 ImageGen 生成，供 TrumanWorld 的 narrative_world 建模使用。图片是概念参考，未导入 UE。以下编号对应原始设计顺序，未按分数重排。

## 风格

| 01 海滨珐琅 · 采用 | 02 陶土村落 | 03 粉彩街区 |
|---|---|---|
| ![](style/01.png) | ![](style/02.png) | ![](style/03.png) |

用深松绿建立大轮廓，暖白留给陶瓷和控件，蜂蜜色木材连接家具与柜台，陶红用于花盆和小面积点缀。宽倒角、少量切面、低反光，避免把高光和投影画进底色。02 的暖色比较密集，03 的粉紫屋顶与现有街区差异较大。

## 推荐组合

| 咖啡机 | 咖啡杯 | 椅子 | 盆栽 | 电视 |
|---|---|---|---|---|
| ![](selected/coffee_machine.png) | ![](selected/cup.png) | ![](selected/chair.png) | ![](selected/plant.png) | ![](selected/tv.png) |

五件均选 01。筛选时先看俯视轮廓、颜色呼应和结构可重建性，再看装饰细节。以下是每件的取舍和实物验收重点。

### 咖啡机

01 的绿色机身与店面同色，冲煮腔清晰，少了 02 和 06 的细蒸汽管。需要确认喷嘴悬空、底盘连续、出水口到托盘之间留有杯高。

 <img alt="1" src="concepts/coffee_machine/01.png" width="180">  <img alt="2" src="concepts/coffee_machine/02.png" width="180">  <img alt="3" src="concepts/coffee_machine/03.png" width="180"> \n <img alt="4" src="concepts/coffee_machine/04.png" width="180">  <img alt="5" src="concepts/coffee_machine/05.png" width="180">  <img alt="6" src="concepts/coffee_machine/06.png" width="180"> \n <img alt="7" src="concepts/coffee_machine/07.png" width="180">  <img alt="8" src="concepts/coffee_machine/08.png" width="180"> \n

### 杯子

01 用绿环呼应机身，杯身与深色凹腔有明度差。03 的矮杯适合作为净空不足时的备选。检查杯耳通孔和杯内空腔。

 <img alt="1" src="concepts/cup/01.png" width="180">  <img alt="2" src="concepts/cup/02.png" width="180">  <img alt="3" src="concepts/cup/03.png" width="180"> \n <img alt="4" src="concepts/cup/04.png" width="180"> \n

### 椅子

01 的深绿坐面在木地板上容易辨认。03 更接近风格图的扶手椅，但占地更大。检查四脚着地及横撑无粘连。

 <img alt="1" src="concepts/chair/01.png" width="180">  <img alt="2" src="concepts/chair/02.png" width="180">  <img alt="3" src="concepts/chair/03.png" width="180"> \n <img alt="4" src="concepts/chair/04.png" width="180">  <img alt="5" src="concepts/chair/05.png" width="180">  <img alt="6" src="concepts/chair/06.png" width="180"> \n

### 盆栽

01 的陶盆与屋瓦相呼应，叶丛比 02 更易分辨。检查叶片厚度及穿插，避免把叶隙填成实心。

 <img alt="1" src="concepts/plant/01.png" width="180">  <img alt="2" src="concepts/plant/02.png" width="180">  <img alt="3" src="concepts/plant/03.png" width="180"> \n <img alt="4" src="concepts/plant/04.png" width="180">  <img alt="5" src="concepts/plant/05.png" width="180">  <img alt="6" src="concepts/plant/06.png" width="180"> \n

### 电视

01 的橙色旋钮和深屏在远处仍有辨识度。04 可供浅色室内替换。检查提手镂空、屏幕和底脚。

 <img alt="1" src="concepts/tv/01.png" width="180">  <img alt="2" src="concepts/tv/02.png" width="180">  <img alt="3" src="concepts/tv/03.png" width="180"> \n <img alt="4" src="concepts/tv/04.png" width="180">  <img alt="5" src="concepts/tv/05.png" width="180">  <img alt="6" src="concepts/tv/06.png" width="180"> \n

## 咖啡机四视图

| 正 | 左 | 背 | 右 |
|---|---|---|---|
| ![](selected/coffee_machine/front.png) | ![](selected/coffee_machine/left.png) | ![](selected/coffee_machine/back.png) | ![](selected/coffee_machine/right.png) |

以 01 的三分之四视图定设计。侧面修正了槽数，双按钮、单喷嘴、四槽和背板用于对照。左右图采用对称设计。各视图仍有轻微透视和倒角差异，背面为推定设计，不能直接作为工程尺寸。首件重建后检查侧面深度、托盘槽向及净空。

## 复现

[场景提示词](style/prompts.json) · [30 张道具提示词](concepts/prompts.json) · [四视图编辑提示词](selected/prompts.json)。键名相对本目录。四视图以咖啡机 01 为参考，数组按编辑顺序排列。selected 下单图为各组 01 的原样副本。有同名视角目录时计划优先使用目录，不混入三分之四图。

```powershell
uv run --project backend --no-sync python tools/unreal/ue.py tripo --references art/references/harbor/selected
```

H3.1，三角面目标 25000，标准贴图与 PBR。只预检，不上传。5 件共预留 150 积分，首件确认后再考虑批量生成。
