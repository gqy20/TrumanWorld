# 开发指南

## 启动

首次安装按[仓库首页](../../README.md#从源码运行)执行。开发环境使用 Python 3.13、uv、Node.js 24（`nvm use`）、pnpm 和 PostgreSQL。Redis 7+ 用于缓存，Docker 用于本地数据库容器。[配置说明](CONFIGURATION.md)列出模型、数据库和日志变量。

| 命令 | 作用 |
|---|---|
| `make backend-install` / `make frontend-install` | 分别安装后端或前端依赖 |
| `make local-dev` | 启动本地 PostgreSQL 容器，迁移并启动前后端 |
| `make dev` | 迁移 `.env` 指定的数据库，启动前后端 |
| `make backend-dev` / `make frontend-dev` | 单独启动后端（18080）或前端（13000） |

## 常用命令

### 打包

`make package-windows` 用静态前端和隔离的 `backend/.venv-build` 生成 Web 单机包。默认产物是 `dist/TrumanWorld/TrumanWorld.exe`，保留旧包时指定其他目录，如 `WEB_DIST=build/web-test`。UE Win64 包使用 `make ue-package` 和 `make ue-release`，见[小镇指南](../operations/TOWN_DEMO.md)。

### 数据库

```bash
make db-start       # 启动 PostgreSQL 容器
make db-stop        # 停止容器
make migrate     # 迁移 .env 当前选择的数据库
make db-clean APPLY=1 # 删除容器（数据会丢失）
make db-status      # 查看容器状态
```

### 代码质量

```bash
make lint           # 后端 Ruff + mypy，前端 ESLint + TypeScript
make format         # Ruff 格式化
make pre-commit     # 运行 pre-commit hooks
cd frontend && pnpm lint      # 单独执行前端 lint
```

### 测试

```bash
make test           # 后端快速测试、前端 Jest、工程和 UE 工具
make backend-test   # 后端 fast pytest（排除 integration）
make backend-integration-test # 后端 integration tests
cd frontend && pnpm build     # 前端生产构建检查
```

## 项目结构

- `backend/app/` 负责 API、仿真和持久化，见[模块分工](../ARCHITECTURE.md)。测试在 `backend/tests/`。
- `frontend/app/` 存放页面，`frontend/components/` 存放组件。使用 pnpm，保留 `pnpm-lock.yaml`。
- `unreal/TrumanWorldUE/` 是 UE 工程，`tools/unreal/` 存放桥接与验收脚本。接口见[联调指南](../../contracts/README.md)。
- `scenarios/` 保存题材、角色和场景资产。

### Scenario 结构

```text
backend/app/scenario/
  base.py
  bundle_world/
    scenario.py
    coordinator.py
    heuristics.py
    seed.py
    state.py
  open_world/
    scenario.py
```

`SimulationService` 按运行保存的 `scenario_type` 选择 `Scenario` 实现。手动推进、自动调度与恢复共用同一场景。启发式行为、初始化和状态更新放在对应场景目录。

新增 scenario 时，最小需要实现的是：

- `with_session`
- `configure_runtime`
- `configure_agent_context`
- `observe_run`
- `build_director_plan`
- `merge_agent_profile`
- `fallback_intent`
- `seed_demo_run`
- `update_state_from_events`

### Scenario Bundle 语义

在 `scenarios/<scenario_id>/scenario.yml` 中定义场景语义。

```yaml
id: harbor_mystery
name: Harbor Mystery
version: 1
adapter: bundle_world

semantics:
  subject_role: protagonist
  support_roles: [ally, cast]
  alert_metric: anomaly_score

capabilities:
  director: true
  subject_alert_tracking: true
  scene_guidance: true
```

`adapter` 选择场景实现，`subject_role` 和 `support_roles` 指定角色，`alert_metric` 指定告警字段。初始化、导演观察与规划、状态更新和回退决策都读取这组语义。

### initial.yml 写法

`initial.yml` 使用统一的 `spawn` 结构和通用告警输入：

```yaml
spawn:
  location: workplace
  goal: greet
status:
  energy: 0.8
  alert_score: 0.1
plan:
  default: patrol
```

`spawn` 指定初始位置和目标。初始化时，`status.alert_score` 写入 `semantics.alert_metric` 指定的字段。

## 调试

### 后端调试

#### 1. 查看日志

```bash
# 设置日志级别
make backend-dev TRUMANWORLD_LOG_LEVEL=DEBUG
```

#### 2. 查询本地容器

```bash
docker exec -it trumanworld-db-test psql -U truman -d trumanworld
```

在 psql 内执行以下查询。

```sql
SELECT id, status, current_tick FROM simulation_runs;
SELECT * FROM events ORDER BY created_at DESC LIMIT 10;
```

#### 3. 检查 API

以下示例使用未启用写保护的本地开发服务。将 `RUN_ID` 替换为创建响应中的 `id`。

```bash
api=http://127.0.0.1:18080/api
curl "$api/health"
curl "$api/ready"
curl -X POST "$api/runs" -H "Content-Type: application/json" \
  -d '{"name":"test-run","scenario_type":"narrative_world","auto_start":false}'
curl -X POST "$api/runs/RUN_ID/start"
```

### 前端调试

编译错误看 Next.js 终端。页面加载失败时，在浏览器 Network 中核对请求地址、状态码及响应，再按请求 ID 查[后端日志](../operations/OBSERVABILITY.md)。

## 测试与 CI

在仓库根运行 `make` 或 `make help` 查看分组命令。使用原生 GNU Make 4.4，Windows 无需 Git Bash。根 Makefile 定义共享变量，`make/*.mk` 按功能维护入口，Python 负责任务执行与进程管理。新增目标需声明 `.PHONY`，在目标行尾用 `##` 写用途，并更新回归检查。

[居民批量实验](UNREAL_AUTOMATION.md#批量实验)统一使用 `make town-*`。单次排障可检查进程和日志，重复的调度、核账和统计放入有测试的项目代码。

| 目的 | 命令和条件 |
|---|---|
| 开发环境 | `make doctor` 列出基础工具版本，`make ue-doctor` 检查 UE 5.9 与编译器 |
| 日常回归 | `make test` 跑非集成 pytest、Jest、工程脚本和 UE Python 测试，无需游戏引擎 |
| 定位失败 | `make backend-test PYTEST_ARGS="-x -v tests/api/test_runs.py"` |
| 文档 | `make docs-check` 检查仓库根目录、`docs/` 和 `contracts/` 的 Markdown 本地链接、图片与标题锚点。所有 `docs/` 页面应能从根 README 逐级访问。外部网址不联网检查。 |
| 工程和契约 | `make engineering-test ue-tools-test contracts-check` |
| CI | `make ci` 检查质量、覆盖率、迁移、集成测试、前端测试和构建，以及工具链与契约 |
| UE | `make ue-test` 编译并执行引擎自动化。`make ue-test-menu ue-test-live` 单测菜单与实时行动 |
| 完整验收 | `make acceptance` 串行运行基础检查、CI、UE 测试与 [30 人演示录像](../operations/UE_HUD_RECORDING.md) |

**使用临时数据库**　已安装 PostgreSQL 服务端工具的 UE 开发机可直接执行下列命令。只验证迁移与集成测试可用 `make db-test-local`。临时集群只监听回环地址，使用随机端口和密码，在退出时关闭并清理。需要已导入的小镇和 Studio 角色、带 NVENC 的 FFmpeg 和同目录的 ffprobe。

```powershell
# 若 PostgreSQL 已在 PATH 上，可省略第一行
$env:PG_BIN = 'D:/tools/pgsql18/pgsql/bin'
make acceptance-local
```

**使用已有测试服务**　运行 `make ci` 或 `make acceptance` 前，设置进程环境变量 `TRUMANWORLD_TEST_DATABASE_URL` 为专用迁移库，设置 `TRUMANWORLD_TEST_POSTGRES_URL` 为同服务上有建库权限的管理连接。前者要求 `postgresql+psycopg`、库名以 `_test` 结尾且无查询参数。后者用于创建并回收临时库。常规开发迁移仍用 `make migrate`，会修改当前配置的数据库。

`make hooks-install` 安装提交钩子，`make pre-commit` 检查全部文件。参见 [GitHub Actions](../../.github/workflows/) 和 [覆盖率配置](../../codecov.yml)。

## 数据库迁移

### 表结构

| 表名 | 说明 |
|------|------|
| `simulation_runs` | Run 生命周期 |
| `agents` | Agent 状态 |
| `locations` | 地点信息 |
| `events` | 事件记录 |
| `relationships` | 关系状态 |
| `memories` | 记忆存储 |

### 执行迁移

```bash
# 查看当前版本
uv run --directory backend --frozen alembic current

# 升级到最新
make migrate

# 回退一个版本
uv run --directory backend --frozen alembic downgrade -1

# 生成新迁移
uv run --directory backend --frozen alembic revision -m "add_new_column"
```

---

## 添加居民

从 [Alice](../../scenarios/narrative_world/agents/alice/) 复制角色结构，在目标场景的 `agents/<id>/` 中配置身份、职业、提示词与技能。初始位置和计划写入 `initial.yml`。角色提示词只写个人差异，全局约束见 [system.md](../../backend/app/agent/prompts/system.md)。用新建世界验证，[存档](../ARCHITECTURE.md#场景与技能配置)继续使用创建时的配置。

## 常见问题

### 端口被占用

```bash
# 检查端口
make check-ports

# 确认占用进程可以停止后再执行
make kill-ports APPLY=1  # 仅通知当前工作树托管的服务退出
```

### 数据库无法连接

1. 检查容器状态：`make db-status`
2. 重启容器：`make db-stop && make db-start`
3. 重新迁移：`make migrate`

### Claude API 调用失败

1. 检查 `.env` 中 `TRUMANWORLD_LLM_API_KEY` 是否配置
2. 检查网络代理设置
3. 可临时切换到 `heuristic` provider 测试仿真逻辑

### 前端无法连接后端

1. 检查 `frontend/.env.local` 中 `NEXT_PUBLIC_API_BASE_URL`
2. 确认后端服务已启动
3. 检查 CORS 配置

### 测试失败

先按失败用例单独复现。依赖缺失时运行 `make backend-install`。涉及 PostgreSQL 的用例需先确认测试库地址，避免使用生产库。


## 变更检查

- 涉及事务时覆盖失败回滚和 seed 提交失败。场景更新区分事务内 `apply_*` 与独立提交的 `persist_*`。
- 后端跨模块变更运行 `make backend-test`，快照或桥接变更加跑 `make contracts-check`。常规 `make backend-integration-test` 只跑数据库等非付费集成，不加载真实 SDK 诊断。
- 日期和计费断言固定业务时钟，过期测试手动推进时间。pytest 与 Jest 每个单测重置随机序列，独立随机生成器显式传种子。并发数据库名保留唯一标识。
- 第三方请求用 `httpx.MockTransport`、假 SDK 或模拟的 `fetch`。后端单测拦截外部网络解析和连接，保留回环地址。Jest 调用未模拟的 `fetch` 会报错。
- 真实 SDK 诊断仅限本地 `make backend-live-sdk-test AI_PAID=1`，可能产生费用，不计入小镇实验共享预算。CI 与常规测试禁用真实 SDK 和付费小镇实验。
- 页面流程放在 `frontend/app/__tests__/`，组件测试就近放在 `__tests__/`。Phaser 投影和状态同步放在 `frontend/components/phaser/__tests__/`，页面测试可模拟绘制运行时。
- 测试文件接近千行时按行为主题拆分。提交约定见[贡献指南](../../CONTRIBUTING.md)。
