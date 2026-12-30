<h1 align="center">Truman World</h1>

<p align="center"><strong>简体中文</strong> · <a href="README.en.md" lang="en">English</a></p>

<p align="center"><strong>你让公寓停了电。走到街上，居民会告诉你什么？</strong></p>

<p align="center">
  <a href="docs/PLAY.md">Windows 试玩指南</a> ·
  <a href="https://home.gqy20.top/projects/trumanworld/">在线体验</a> ·
  <a href="docs/README.md">文档</a> ·
  <a href="ROADMAP.md">路线图</a> ·
  <a href="CHANGELOG.md">更新记录</a>
</p>

![海滨小镇实机主菜单，海岛中央的广场连接住宅、商店和办公区](docs/images/ue-town.jpg)

在这座 UE5 海滨小镇，6 位核心居民和最多 24 位普通居民有自己的日程。你可以给他们制造一点麻烦，也可以走进街区，亲自问问刚才发生了什么。

## 同一次停电，两本笔记

| 06:15 · 楚门在公寓门口遇见 Emma | 07:10 · 换成 Emma，走进咖啡馆 |
|---|---|
| ![楚门按 T 向 Emma 输入中文问题，右侧显示两条调查笔记](docs/images/ue-talk.jpg) | ![Emma 在咖啡馆查看自己的余额和一条转述记录](docs/images/ue-cafe.jpg) |
| **你看到的，和别人告诉你的。** 楚门调查现场，再询问 Emma。两条记录指向同一次停电。他把亲历的那条分享给了 Emma。 | **同一局，每个人知道的事不同。** 接管 Emma 后，只能翻到她收到的那条转述。 |

这组画面来自 [30 人独立客户端实测](docs/engineering/INTEGRATION_TESTING.md#可玩小镇-int-019)。07:15，Emma 买了一杯 1.50 元的咖啡。退出重启后，小镇从第 17 步继续。

你知道是谁关了灯。楚门只知道，灯灭了。

在《楚门的世界》里，楚门走到那扇门前时，导演还在劝他留下。门外有什么，楚门并不知道。

> 这正是自由的代价——它不一定更好，但它是你的选择。

如果有一天，楚门决定留下来，你会像他走出去时那样，为他高兴吗？

## 同一份约定，三个明天

居民昨晚约好去广场。复制同一份清晨存档，改变广场的供电情况，看看他们能不能记住约定、重新协商并赴约。

| 无干预 | 停电 5 分钟 | 停电 50 分钟 |
|---|---|---|
| 06:15 在广场见面 | 06:20 恢复原约 | 06:25 改在咖啡馆见面 |

在仓库根目录运行 `make town-benchmark-view` 查看对照图，或用 `make town-benchmark` 输出 JSON。安装好[后端依赖](docs/engineering/UNREAL_AUTOMATION.md#离线社会行为基准)后，无需 UE、PostgreSQL 或 API 密钥。

另两组[30 人固定场景](docs/engineering/INTEGRATION_TESTING.md#续谈与营业复议-int-026)分别改变居民能否提起昨日话题，以及咖啡馆延时后有没有晚间顾客。第一组检查相同的三句对话是否真的接续了旧话题。第二组跟踪店员提议、居民表决，以及读档后同一位顾客在 21 点能否买到咖啡。

[世界分支](backend/app/experiments/checkpoint.py) · [记忆来源](backend/app/sim/knowledge.py) · [复现实验](backend/scripts/town_benchmark.py) · [30 人跨日对照与局限](docs/engineering/INTEGRATION_TESTING.md#跨日四组阶段结果)

## 第一次进镇

完整解压 Windows 试玩包，双击 **TrumanWorld.exe**，选择「开始体验」。也可以选择 **自定义世界 → 6、12 或 30 人 → 选择身份 → 进入小镇**。默认离线运行，无需 API 密钥。顶部随时可切换身份，按 <kbd>P</kbd> 暂停，右上角保存并返回。

- **导演**　选海滨公寓，点「断电 3 步」。等世界推进，再切到楚门。也可以打开「导演工作台」调天气、变速或查看时间线。
- **楚门**　用 <kbd>WASD</kbd> 步行，按 <kbd>E</kbd> 调查。点选身边的居民，按 <kbd>T</kbd> 输入中文，回车发送。试试「明天下午三点一起去咖啡馆喝咖啡吧」，等对方提出时间再确认。
- **居民**　从名单接管另一人。按 <kbd>J</kbd> 翻笔记，选一条后按 <kbd>F</kbd> 追问或点击分享。进咖啡馆拿豆、冲泡、坐下喝咖啡，或按 <kbd>B</kbd> 直接购买。
- **观察者**　交还角色，看居民如何继续生活。按 <kbd>1</kbd> 看全岛，<kbd>Tab</kbd> 换人，<kbd>8</kbd> 自动跟拍。

[身份与按键](docs/PLAY.md#身份与按键) · [存档位置与备份](docs/PLAY.md#存档与恢复) · [本地录制一局](docs/operations/UE_HUD_RECORDING.md)

## 换个视角看小镇

**Web 导演台**可以创建长期运行的世界，查看人物关系、地点状态和事件时间线。适合追查居民改变计划的原因。

<details>
<summary>浏览 Web 导演台的五个界面</summary>

![Web 导演控制台的世界视图](docs/images/world-view.jpg)

| 人物详情 | 地点详情 |
|---|---|
| ![人物详情](docs/images/agent-detail.png) | ![地点详情](docs/images/location-detail.png) |
| **导演干预** | **事件回放** |
| ![导演干预](docs/images/director-console.png) | ![事件回放](docs/images/event-timeline.png) |

</details>

<details>
<summary>选择 UE 启动方式 · 本地游戏、编排剧情、自由镜头与实时跟拍</summary>

| 入口 | 用途 |
|---|---|
| `Play.cmd` | 完整 Win64 包，自主模拟、四种身份与本地存档 |
| `StartDemo.cmd` | 观看一天的编排剧情 |
| `Director.cmd` | 自由取景、查看室内，快照时间固定 |
| `make ue-live` | 已打包客户端和本机后端依赖，每次创建临时世界 |
| `make ue-build ue-play` | UE 5.9 开发机，需[小镇与角色资产](docs/operations/TOWN_DEMO.md) |

</details>

## 从源码运行

<details>
<summary>从源码启动 Web 控制台</summary>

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

</details>

## 开发与验证

[开发环境](docs/engineering/DEVELOPMENT.md) · [CLI](docs/engineering/CLI.md) · [系统架构](docs/ARCHITECTURE.md) · [跨端契约](contracts/README.md) · [贡献指南](CONTRIBUTING.md)

`make test` 运行后端非集成测试、前端 Jest、工程和 UE 工具测试。配置独立 PostgreSQL 测试库后运行 `make ci`。UE 开发机用 `make acceptance-local` 创建临时数据库并验收完整游戏流程，详见[开发指南](docs/engineering/DEVELOPMENT.md#测试与-ci)。

[MIT 许可](LICENSE) · [作者主页](https://home.gqy20.top/) · 记忆与规划设计参考 [Generative Agents](https://github.com/joonspk-research/generative_agents)，角色配置参考 [IssueLab](https://github.com/gqy20/IssueLab)。

---

<p align="center">
  <em>当你在屏幕前观看楚门时——<br>
  你是否想过，你和电影里那些坐在电视机前、日复一日观看楚门生活的观众，有什么不同？</em>
</p>

<p align="center">
  <em>我们每个人，是不是也生活在某个巨大的“楚门的世界”里？</em>
</p>

<p align="center">
  <em>也许你也是某个世界的“楚门”。也许你身边的他和她，也是“演员”。你无法知道。<br>
  但这不妨碍你此刻的困惑、喜悦、悲伤——是真实的。</em>
</p>

<p align="center"><strong>你是观众，也是陪伴者。</strong></p>
