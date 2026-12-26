# 后端与 UE 并行开发

| 工作树 | 分支 | 负责范围 |
|---|---|---|
| TrumanWorld | main | UE、tools/unreal/、资产、Web 前端、CI、依赖 PR、合并和 Win64 验收 |
| TrumanWorld-Agent | feat/agent-world | backend/、agents/、scenarios/、迁移及[多智能体后端](AGENT_WORLD_ARCHITECTURE.md) |

每次开始先运行 `git rev-parse --show-toplevel` 和 `git status -sb`。聊天窗口可能仍默认打开主目录。后端命令显式指定新工作树，独立安装 uv 环境，隔离数据库与输出目录。后端可跳过 LFS 下载，不能在该副本验收 UE 资产。

1. 内部实现按目录并行。修改公开字段、动作、地图、关联号或公共构建配置前，在[清单](INTEGRATION_BACKLOG.md)约定同一项的负责人、示例、旧版行为和验收条件。由一方编辑共享文件，另一方通过提交同步。
2. 内部替换同时更新调用方、配置、测试和夹具，删除失效实现。公开契约由提供方先提交结构、样例和测试，消费方再接入。需要独立发布新旧客户端时保留过渡读取；同步升级时记录不兼容范围、数据迁移和恢复办法。不得降级绕过快照、权限或事务校验。
3. 两端分别提交，交接提交号、验证结果、配置或迁移影响。后端维护自己的设计进度，主线统一更新总路线图和 CHANGELOG。工作树只共享 Git 对象，未提交内容互不可见。
4. 合并前双方运行[联调检查](INTEGRATION_TESTING.md)。主线运行 `git merge-tree --write-tree main feat/agent-world` 预检文本冲突。在干净工作树按约定合并，重新运行检查。语义冲突按契约处理，避免整份文件覆盖。失败时暂停发布并保留两端提交供复现。
5. 主线推送后记录共同提交号。后端下一轮开始前，在干净的后端工作树运行 `git merge --ff-only main` 和 `uv sync --directory backend --frozen`。有未提交修改或分叉时先保留工作并协商合并，不重置分支。不在两个工作树共用 .env、虚拟环境或数据库。

## 验收与交接

- 后端使用 uv，按 Makefile 执行 lint、类型检查和非集成测试。迁移在隔离库验证，注明数据库类型和未跑的集成测试。
- 前端从 frontend/ 运行仓库指定的 pnpm，验证冻结安装、lint、Jest 和生产构建。UE 改动按[自动化手册](UNREAL_AUTOMATION.md)留下运行号和截图。
- 交接写清分支与提交、涉及的 INT 编号、变更路径、验证命令及结果、迁移和已知风险。联调使用明确的提交版本，进行中的工作树只作探索。
