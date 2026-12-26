# 后端与 UE 并行开发

| 工作树 | 分支 | 负责范围 |
|---|---|---|
| TrumanWorld | main | UE P2、unreal/、tools/unreal/、资产与 Win64 验收 |
| TrumanWorld-Agent | feat/agent-world | backend/、agents/、scenarios/、迁移及[多智能体阶段 A](AGENT_WORLD_ARCHITECTURE.md)起的后端工作 |

每次开始先运行 `git rev-parse --show-toplevel` 和 `git status -sb`。聊天窗口可能仍默认打开主目录。后端命令显式指定新工作树，独立安装 uv 环境，隔离数据库与输出目录。后端可跳过 LFS 下载，不能在该副本验收 UE 资产。

1. 内部实现按目录并行。修改公开字段、动作、地图、关联号或公共构建配置前，在[清单](INTEGRATION_BACKLOG.md)约定同一项的负责人、示例、旧版行为和验收条件。由一方编辑共享文件，另一方通过提交同步。
2. 提供方先提交兼容扩展、结构和测试，消费方再接入并验证旧样例。破坏性改动先支持两种格式，确认旧消费者退出后另行删除旧格式。
3. 两端分别提交，交接提交号、验证结果、配置或迁移影响。后端维护自己的设计进度，主线统一更新总路线图和 CHANGELOG。工作树只共享 Git 对象，未提交内容互不可见。
4. 合并前双方运行[联调检查](INTEGRATION_TESTING.md)。主线运行 `git merge-tree --write-tree main feat/agent-world` 预检文本冲突。在干净工作树按约定合并，重新运行检查。语义冲突按契约处理，避免整份文件覆盖。失败时暂停发布并保留两端提交供复现。
