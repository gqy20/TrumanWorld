# Changelog

> 所有重要变更将记录在此文件中

格式参考：[Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)

---

## [Unreleased]

### Added
- 世界舞台新增可切换的"像素质感"渲染：低分辨率渲染目标 + 最近邻放大（A Short Hike 式真像素化）+ Bayer 有序抖动色阶量化 + 暗角，默认开启，舞台右下角可一键对比

### Changed
- 世界舞台居民从程序化体素小人改为程序化像素精灵（16×22 手工像素稿 + 按居民稳定配色，idle/walk 帧动画 + 2Hz 离散呼吸 + 贴地阴影），正面视角与正南相机匹配
- 世界舞台布局改为街区网格：地块吸附 4 单位粗网格、矩形地块/台地取代圆形草盘、道路统一走曼哈顿 A* 横平竖直（authored 导航只决定地块期望位置，不再直接决定道路形态）
- 世界舞台相机从 45° 等距改为正南 3/4 俯视：世界横轴在屏幕上保持水平，呈现经典俯视角 RPG 的"横平竖直"读感
- 世界舞台光照改为定向光主导：压低半球环境光、降低太阳高度角拉长投影，补偿正南视角下建筑的立体感
- 世界舞台新增无限草地衬底，平移镜头时不再出现世界边界外的虚空留白；平移范围被限制在世界整体边界的 1.75 倍以内，拖到边界即停
- 世界舞台补充程序化像素纹理：屋面 cone 获得瓦片横纹（错缝双色带）、草地衬底获得稀疏噪点颗粒，均为确定性散列生成的乘法贴图
- 世界舞台新增落地感与氛围效果：建筑/行道树径向接触阴影、海面波光漂纹（3Hz 离散步进）、傍晚/夜晚路灯暖晕；对话气泡、活动标签与舞台按钮改为硬边框像素风容器

### Removed
- 移除世界舞台的距离雾，避免清晨等时段画面大面积发白影响观察
- 移除世界舞台四条不与街道对齐的装饰性道路出口（网格化后它们会浮空或扎进海里）
- 可读取现有 run 或推进 tick 的运行质量评估 CLI，输出动作、导演、主体告警、记忆与性能指标
- 数据库 readiness 探针 `/api/ready`，供部署切流前检查关键依赖
- Voxel plot / parcel 布局模型、入口、角色锚点和标准场景无重叠测试
- PostgreSQL integration tests 进入 GitHub Actions

### Fixed
- 运行质量评估禁止与自动调度并发推进 tick，并将 agent 记忆快照合并为单次批量查询
- 删除 run 时同步清理治理案件、限制和经济状态/日志
- 世界 pulse 首次轮询、时间线筛选分页与迟到响应竞态
- Demo 权限状态请求失败时改为只读 fail-closed
- Docker 开发链路统一使用 `uv --group dev` 和 pnpm
- Git hooks 安装入口、CI path filters 与 Railway config-as-code 漂移

### Changed
- Director 单次预算提高到 `$0.20`，并禁用不需要的 Claude SDK 工具上下文以降低调用成本
- 非开发环境必须设置 `TRUMANWORLD_DEMO_ADMIN_PASSWORD`
- Railway 使用仓库根目录构建、pre-deploy 迁移和数据库 readiness healthcheck
- 世界页改进窄屏滚动与侧栏覆盖行为

---

## [v0.1.0] - 2026-03-07

### Added
- GitHub Actions CI 工作流 (Python lint + pytest)
- GitHub Actions 前端 CI 检查 (lint + build)
- pytest 覆盖率报告集成 Codecov
- OpenAPI 文档增强 (tags, summaries, descriptions, examples)
- README.md 添加 CI 和 Codecov 徽章
- GitHub 仓库配置 topics 和 description
- 初始项目骨架
- MVP 产品与技术文档
- `agents/` 配置驱动的 Agent 注册表
- FastAPI 后端基础架构
- Next.js 导演控制台骨架
- SQLAlchemy 数据模型
- Alembic 迁移配置
- Makefile 开发命令
- MIT License 文件
- 开发文档：DEVELOPMENT.md, INDEX.md, CONTRIBUTING.md

### Changed
- README 重构为产品宣传风格
