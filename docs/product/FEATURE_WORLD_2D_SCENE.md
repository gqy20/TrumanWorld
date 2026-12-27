# Godot 2D 世界页提案（2026-03-11）

历史方案只替换地图渲染。React + SWR 管理快照、时间线与详情，Godot 从宿主接收数据。后续实验见 [Godot 3D](../engineering/GODOT_WORLD_IMPLEMENTATION.md)，Web 舞台见 [3D Stage V2](FEATURE_3D_STAGE_V2.md)。

## 推荐的页面结构

世界页整体结构不建议大改，继续沿用现有三栏布局：

- 顶部：标题 + 世界状态栏
- 左侧：Godot 世界场景
- 中间：世界健康度 + 地点详情
- 右侧：故事时间线
- 弹窗：Agent / Location / Timeline 详情

这样做的好处：

- 保持已有信息架构
- Godot 只承担世界渲染职责
- 不影响现有世界页的操作习惯

## 推荐的模块边界

### React 负责

- 获取世界快照
- 轮询和缓存
- 右侧面板和弹窗
- 时间线与系统控制
- 把世界数据整理成场景 DTO
- 处理 Godot 交互回传

### Godot 负责

- 地图背景和建筑层
- agent 角色 sprite
- 移动动画
- 镜头缩放和拖拽
- 热点高亮
- 对话冒泡渲染
- 命中检测与点击回传

### 后端负责

- 世界状态权威数据
- 结构化事件
- 对话事件中的可展示文本
- 继续维持当前 API 语义

## 数据桥接原则

不建议让 Godot 直接消费完整 `WorldSnapshot`。

推荐由 React 整理成更窄的 DTO，再发给 Godot。

推荐 DTO 类型：

- `SceneLocation`
- `SceneAgent`
- `SceneBubbleEvent`
- `SceneSelectionState`

推荐消息方向：

React -> Godot

- `scene_sync`
- `bubble_enqueue`
- `selection_sync`

Godot -> React

- `location_clicked`
- `agent_clicked`
- `bubble_clicked`

这样做的好处：

- 降低 Godot 对后端协议的耦合
- 允许 React 持续作为唯一业务编排层
- 未来替换渲染器时成本更低

## 对话冒泡设计结论

对话冒泡应该做，而且优先级很高。

原因：

- 角色移动只能说明“人在移动”
- 对话冒泡才能说明“剧情在发生”

但冒泡不能做成聊天窗口，而应当是“事件可视化层”。

### 冒泡显示原则

- 只显示 `talk` 类事件
- 默认只显示短文本
- 普通事件短停留，重要事件长停留
- 同一地点同时最多显示 `1-2` 个冒泡
- 同一角色短时间内不要连续弹太多

### 冒泡文本来源

前端需要稳定可展示文本。

推荐在事件 payload 中补一个字段：

```json
{
  "display_text": "Truman 小声问 Bob 今天会不会下雨"
}
```

前端和 Godot 应优先依赖 `display_text`，而不是临时拼模板句。

### 冒泡定位

优先级从高到低：

- actor 头顶
- actor 与 target 中点
- location 锚点

### 冒泡与时间线联动

- 点击冒泡后，打开时间线并定位到对应事件
- 时间线选中事件后，Godot 场景高亮相关地点或角色

## 当时的部署假设

Next.js 托管 `frontend/public/godot/world/`，后端和数据库留在私网。

### 真实需要关注的问题

真正的复杂点不在 Railway，而在 Godot Web 导出模式。

如果使用单线程 Web 导出：

- 最省事
- 更适合第一版

如果使用多线程 Web 导出：

- 需要额外响应头
- 涉及 `COOP / COEP`
- 部署和调试成本更高

因此第一版建议优先采用：

- `Godot 4.x`
- `GDScript`
- 单线程 Web 导出
