# Truman World

海滨小镇里有六名居民。你可以让咖啡馆临时停业，跟拍原本要去喝咖啡的人，再到时间线查看他们去了哪里、和谁交谈。导演能改变环境，居民自行决定下一步。

[在线体验](https://home.gqy20.top/projects/trumanworld/) · [Windows 演示](docs/operations/TOWN_DEMO.md) · [文档](docs/README.md) · [路线图](docs/engineering/roadmap.md) · [更新记录](CHANGELOG.md)

![Web 导演控制台的世界视图](docs/images/world-view.jpg)

## 选择演示方式

| 目标 | 入口 | 运行条件 |
|---|---|---|
| 看一天的编排剧情 | `StartDemo.cmd` | 解压完整 Win64 包，无需后端 |
| 自由切换镜头、查看室内 | `Director.cmd` | 同一份离线快照，世界时间不推进 |
| 跟拍自主行动的居民 | `make ue-live` | 本机已有 `dist/UE-Demo/Windows/` 和后端依赖。每次建立临时世界 |
| 在导演、楚门和观察者间切换 | `make ue-build ue-play` | UE 5.9 开发机，需[小镇与角色资产](docs/operations/TOWN_DEMO.md) |
| 创建长期运行的世界、查询人物和事件 | Web 导演控制台 | 启动下方服务，数据保存在所选数据库 |

## 本地启动 Web 控制台

需要 Python 3.13、uv、Node.js 24、pnpm 和 GNU Make 4.4。以下命令可在 PowerShell 或 Bash 中执行。已有配置时跳过对应的复制命令。

```bash
git clone https://github.com/gqy20/TrumanWorld.git
cd TrumanWorld
cp .env.example .env
cp frontend/.env.local.example frontend/.env.local
make help
make doctor
make install
```

首次体验可在 `.env` 中将 `TRUMANWORLD_AGENT_BACKEND` 和 `TRUMANWORLD_DIRECTOR_BACKEND` 都设为 `heuristic`。

- **使用本地容器**　启动 Docker 后执行 `make local-dev`。
- **使用已有 PostgreSQL 或 Neon**　核对 `.env` 中的 `TRUMANWORLD_DATABASE_URL` 后执行 `make dev`。此命令会迁移目标数据库。

打开 [Web 控制台](http://127.0.0.1:13000)，创建 `narrative_world` 并启动。后端 API 地址为 `http://127.0.0.1:18080/api`。也可以在仓库根目录执行 `make cli CLI_ARGS="run list"` 查看运行列表。

<details>
<summary>查看人物、地点、干预和回放界面</summary>

| 人物详情 | 地点详情 |
|---|---|
| ![人物详情](docs/images/agent-detail.png) | ![地点详情](docs/images/location-detail.png) |
| **导演干预** | **事件回放** |
| ![导演干预](docs/images/director-console.png) | ![事件回放](docs/images/event-timeline.png) |

</details>

## 开发与验证

[开发环境](docs/engineering/DEVELOPMENT.md) · [CLI](docs/engineering/CLI.md) · [系统架构](docs/engineering/CURRENT_ARCHITECTURE.md) · [跨端契约](contracts/README.md) · [贡献指南](CONTRIBUTING.md)

`make test` 运行后端非集成测试、前端 Jest、工程和 UE 工具测试。配置独立 PostgreSQL 测试库后运行 `make ci`。UE 开发机用 `make acceptance-local` 创建临时数据库并验收完整游戏流程，详见[开发指南](docs/engineering/DEVELOPMENT.md#测试与-ci)。

[MIT 许可](LICENSE) · [作者主页](https://home.gqy20.top/) · 记忆与规划设计参考 [Generative Agents](https://github.com/joonspk-research/generative_agents)，角色配置参考 [IssueLab](https://github.com/gqy20/IssueLab)。
