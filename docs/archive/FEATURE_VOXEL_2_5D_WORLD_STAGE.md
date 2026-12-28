# Web 体素舞台

2026-08-01 的实现快照。后续美术与资产规范见 [3D Stage V2](../product/FEATURE_3D_STAGE_V2.md)。

## 渲染与交互基线

- Three.js 保留为底层引擎，并由 React Three Fiber v9 管理 Canvas、相机和事件生命周期
- voxel Canvas 使用 `next/dynamic` 在客户端按需加载，不进入世界页首屏的同步模块图
- `SceneWorld -> VoxelScenePlan` 已拆成纯函数，可独立测试
- Road Graph 已根据 plot entrance 生成确定性道路，支持中心 hub、建筑避让和四向连接元数据
- 类型化 Prefab 已覆盖 home、cafe、office、library、hospital、plaza、green 与 generic，并按入口方向旋转立面
- plaza 已从“通用房屋”改为铺装、喷泉、纪念物和长椅组成的公共空间
- 地面、道路和建筑按材质与阴影属性合并为 `InstancedMesh` 批次
- 所有角色部位合并为单个带 instanceColor 的动态 `InstancedMesh`；每个部位仍保留独立矩阵，因此路径移动、转向、步态和点击交互不受影响
- 舞台容器通过 `data-voxel-*` 属性暴露 FPS、draw calls、三角形、geometry 和 texture 数量，便于无侵入浏览器回归与性能基线采集
- 当前 6 角色基准场景从 74 draw calls 降至 22，三角形数量保持 6348，视觉输出保持一致
- 选中态独立为 selection layer，不再因选中地点或角色重建 WebGL renderer
- 正交相机根据 ScenePlan bounds 和 viewport aspect 自动取景，移动端舞台高度已单独收敛
- 桌面端已支持滚轮缩放、鼠标拖拽平移、地点/角色点击聚焦和一键重置镜头
- 聚焦与重置使用 220ms 缓动，并尊重 `prefers-reduced-motion`
- 拖拽使用移动阈值并抑制松手后的误点击；窄屏普通滚轮保留给页面滚动
- 视图切换已移入舞台浮层，桌面端支持一键聚焦舞台并用 Escape 恢复信息栏
- 应用外壳在窄屏恢复页面纵向滚动，舞台下方信息不再被 viewport 裁切
- 最近 speech/talk 已通过 DOM overlay 投影到人物或地点锚点，并随相机缩放、平移同步
- 最近 move 已映射到 Road Graph，以逐渐增大的琥珀色路标表达移动方向
- 事件层使用 9 秒气泡和 7 秒路径 TTL，支持显隐；窄屏只展示最新一条气泡
- 生产世界页不再依赖 Phaser 导出的视图切换组件，Phaser 仅作为 legacy 实现保留
- scenario UI 配置已将 renderer 从 `pixel` 收口为 `voxel`

当时 R3F 在 Three.js r183+ 下会报告 `THREE.Clock` 弃用警告。以下接口和数据结构对应当时的设计。

## 目标架构

### React 负责

- 获取和轮询 `WorldSnapshot`
- 生成 `SceneWorld`
- 持有选中态、弹窗、右侧信息面板
- 向 voxel renderer 传入只读 scene DTO
- 接收 renderer 点击事件

### Voxel Renderer 负责

- Three.js scene/camera/lighting 生命周期
- 根据 scene DTO 构建 2.5D voxel world
- 根据 selection 更新高亮
- 提供 location/agent hit testing
- 不直接依赖后端 API

### Scene Planning 层负责

建议新增独立模块，例如：

```text
frontend/components/voxel/
  scene-plan.ts
  plot-layout.ts
  road-graph.ts
  prefabs.ts
  materials.ts
  VoxelWorldRenderer.tsx
```

职责：

- `plot-layout.ts`：把 locations 分配到 plot
- `road-graph.ts`：根据 plot entrance 生成道路
- `prefabs.ts`：根据 location type 生成建筑/环境 prefab
- `materials.ts`：统一颜色、材质和光照参数
- `scene-plan.ts`：输出 renderer 可消费的 plan

### Renderer 分层

建议渲染器内部按层组织：

```text
WorldRoot
  GroundLayer
  RoadLayer
  PlotLayer
  BuildingLayer
  PropLayer
  AgentLayer
  SelectionLayer
```

原则：

- 地面和道路优先可批量/实例化
- 建筑和道具可以先用 prefab group
- agent 保持独立对象，便于动画
- selection ring、hover outline 与主体 mesh 分开
- 文字、气泡、详情提示优先 DOM overlay，不放入 3D 世界

### DOM Overlay 分层

建议在 renderer 容器中增加 overlay root：

```text
<div className="voxel-stage">
  <canvas />
  <div className="voxel-stage-overlay">
    hover card
    event bubble
    controls
  </div>
</div>
```

overlay 内容：

- hover location card
- selected location mini status
- speech/talk bubble
- camera controls
- renderer debug toggle

避免：

- 常驻地点名称
- 常驻 agent 名称
- 长文本气泡堆叠在世界里

## 数据模型

### Plot

```ts
type VoxelPlot = {
  id: string;
  locationId: string;
  type: string;
  center: { x: number; z: number };
  size: { width: number; depth: number };
  footprint: { width: number; depth: number };
  entrance: { x: number; z: number };
  agentAnchors: Array<{ x: number; z: number }>;
  decorationAnchors: Array<{ x: number; z: number; kind: string }>;
};
```

补充字段：

```ts
type VoxelPlot = {
  elevation: number;
  district: "home" | "commerce" | "civic" | "green" | "center";
  entranceDirection: "north" | "east" | "south" | "west";
  clickableBounds: {
    center: { x: number; y: number; z: number };
    size: { width: number; height: number; depth: number };
  };
};
```

约束：

- `center` 使用世界网格坐标，不使用屏幕坐标
- `footprint` 必须小于等于 `size`
- `entrance` 必须在 plot 边缘或边缘外一格
- `agentAnchors` 不应落入 building footprint
- `decorationAnchors` 不应落入 road graph

### Road Graph

```ts
type VoxelRoadTile = {
  x: number;
  z: number;
  connections: {
    north: boolean;
    east: boolean;
    south: boolean;
    west: boolean;
  };
  role: "main" | "connector" | "plaza";
};
```

生成规则：

- 所有 plot entrance 必须可达中心 plaza
- connector 优先走曼哈顿路径
- pathfinding 避开 occupied footprint
- 若 connector 与主路重叠，合并为同一个 tile
- road role 影响材质和高度

### Prefab

```ts
type VoxelPrefab = {
  id: string;
  blocks: VoxelBlock[];
  hitTarget: "location" | "agent" | "none";
};

type VoxelBlock = {
  position: { x: number; y: number; z: number };
  size: { width: number; height: number; depth: number };
  material: string;
  castShadow?: boolean;
  receiveShadow?: boolean;
};
```

建议补充：

```ts
type VoxelHitTarget = {
  kind: "location" | "agent" | "event";
  id: string;
};

type VoxelScenePlan = {
  bounds: {
    minX: number;
    maxX: number;
    minZ: number;
    maxZ: number;
  };
  plots: VoxelPlot[];
  roads: VoxelRoadTile[];
  prefabs: VoxelPrefab[];
  agents: VoxelPrefab[];
};
```

`VoxelWorldRenderer` 只负责把 `VoxelScenePlan` 渲染出来。这样 scene planning 能用纯函数测试。

## Coordinate System

建议统一坐标约定：

- `x`：左右方向，向右为正
- `z`：前后方向，向屏幕后方为负或正需固定
- `y`：高度
- 一个 ground tile = `1 x 1`
- 角色高度约 `0.8`
- 普通建筑占地约 `1.4 x 1.4`
- 大建筑占地约 `2 x 2`
- plot 建议至少 `2.5 x 2.5`

相机：

- 使用 orthographic camera
- 默认角度：`position = (8, 7, 8)`，`lookAt = (0, 0, 0)`
- 根据 scene bounds 自动调整 zoom/frustum

## Material System

建议 material key：

```ts
type VoxelMaterialKey =
  | "grass"
  | "grassAlt"
  | "road"
  | "curb"
  | "plot"
  | "wallWarm"
  | "wallCool"
  | "wallStone"
  | "roofRed"
  | "roofBlue"
  | "roofGreen"
  | "glass"
  | "wood"
  | "leaf"
  | "highlight";
```

材质策略：

- 第一阶段继续 `MeshLambertMaterial`
- 同色材质复用，不要每个 block 创建新 material
- 高频 block 可共用 `BoxGeometry`
- 后续可按 material key 做 instanced mesh

## Public Component API

`VoxelWorldRenderer` 保持小 API：

```ts
type VoxelWorldRendererProps = {
  sceneWorld: SceneWorld;
  highlightedLocationId?: string | null;
  highlightedAgentId?: string | null;
  cameraFocusRequest?: VoxelCameraFocusRequest | null;
  onLocationClick?: (locationId: string) => void;
  onAgentClick?: (agentId: string) => void;
};
```

不要把 renderer 内部 camera、material、debug 状态暴露给页面。若需要 debug，可用内部 query/local state。

## Scene Plan API

```ts
function buildVoxelScenePlan(sceneWorld: SceneWorld): VoxelScenePlan;
```

输入只有 `SceneWorld`。不要输入 React state、DOM size 或 Three.js 对象。

## Testing Plan

### Unit Tests

- plot layout deterministic
- duplicate location spreading
- road graph connects every entrance
- prefab block count and hit target metadata
- material palette returns stable values

### Component Tests

- world page renders voxel stage by default
- location click opens location modal
- agent click opens agent modal
- switching to SVG map still works

### Visual Verification

至少检查：

- desktop 1280x720
- desktop 1440x900
- narrow layout 390x844

验收重点：

- 主体不空
- 主体居中
- 无明显蓝色背景残留
- 建筑不互相压叠
- 文字不遮挡主场景

### Regression Tests

需要防止以下回归：

- 新 location type 导致 renderer crash
- 空世界导致 blank/exception
- duplicate location 全部堆叠
- SVG fallback 切换失效
- click target 指向错误 id
- unmount 后仍有 canvas 或事件监听残留

### Manual QA Script

1. 打开 world page。
2. 确认默认是 voxel stage。
3. 点击一个建筑，确认 location modal 打开。
4. 点击一个角色，确认 agent modal 打开。
5. 切换到 SVG map，再切回 voxel stage。
6. 在桌面端验证滚轮缩放、拖拽平移和重置镜头，确认拖拽不会误开地点弹窗。
7. 改变窗口宽度，确认 stage 不空、不拉伸。
8. 在 390x844 下从舞台区域滚动，确认页面能进入健康面板和地点列表。
9. 检查右侧面板不遮挡主场景。
10. 确认 speech/talk 气泡随缩放和平移移动，move 路标沿道路出现。
11. 关闭并重新打开舞台事件层，确认 Canvas 交互和自动过期不受影响。

## 资源释放

切换 SVG 和 Voxel 时检查 Canvas 数量。卸载后应释放 WebGL 上下文、几何体、材质和事件监听器。
