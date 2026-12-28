# Win64 试玩版与存档

## 首次进入

完整解压 `TrumanWorld-0.1.0-alpha.2-Windows-x64-Portable.zip`，保留同级的 Runtime，双击 **TrumanWorld.exe**。默认使用内置本机服务，离线运行，不需要开发工具或模型密钥。需要支持 D3D12 的 Windows x64、显卡驱动和 VC++ x64 运行库。首次打开会检查设备及存档路径，低内存设备预设低画质。

- **开始体验** 新建 12 人世界。从观察者开始，选择导演、停电、切到楚门调查，按 T 输入问题并回车。可以切换到另一位居民，再回导演工作台。引导可跳过，停电会随时间恢复。
- **交谈** 靠近并选中居民后按 T。消息排队后会显示等待时间。对方离开时重新靠近并选人，消息不会转给其他人。
- **自定义世界** 选择人数和身份。**继续游玩** 优先打开上次世界和身份。找不到上次记录时回到可用存档的观察视角。
- **我的世界** 选择指定存档或进入「管理与备份」。进入管理器前先关闭本地世界服务。复制只针对所选世界，导出和恢复针对整个存档库。分享备份会同时分享个人笔记和交谈，请妥善保管。
- **显示设置** 点选切换分辨率、画质和帧率上限，保存后重新打开菜单。**观看演示** 使用预先编排的快照，不写入游戏进度。
- **保存并返回** 等待当前步结算后返回菜单。正常退出后再移动或替换安装目录。切换版本时首次打开旧库会尝试备份，未知结构的旧库请用原版恢复。

数据放在 `%LOCALAPPDATA%\TrumanWorldUE\Saved`。其中 `LocalWorlds` 保存世界，`display.txt` 保存画质，`last-world.json` 记录继续入口，`startup.log` 记录最近一次启动。发生故障可尝试低画质重启或管理备份。不要在运行中替换数据库或删除锁文件。

## Development 调试包


完整解压发行包，先运行 `Check.cmd` 核对文件，再双击 `Launch.cmd`。选择「本机游戏」后设置分辨率、画质和帧率上限。也可直接双击 `Play.cmd` 进入游戏菜单。玩家无需安装 UE 编辑器、Python、uv、PostgreSQL 或 FFmpeg。Windows 仍需具备游戏所需的系统运行库和支持 D3D12 的显卡驱动。

菜单支持新建 6、12、30 人小镇及继续存档。选择居民时先进入观察视图再选具体人物。正常返回菜单或退出时宿主暂停世界，释放当前身份。已安装或解压到工作树外的客户端将存档写入 `%LOCALAPPDATA%\TrumanWorldUE\Saved\LocalWorlds\live.sqlite`。关闭游戏和宿主后再复制整个 LocalWorlds 目录备份。不要在运行中替换文件或删除 host.lock。

开发检出目录下的 `dist/UE-Demo/Windows` 默认使用 `build/automation/TrumanWorldUE/Saved`。通过环境变量 `TRUMANWORLD_UE_USER_DIR` 可另选独立用户目录，其下会创建 Saved。编辑器的本地世界与客户端分开保存，不自动导入。不要让两个进程共用同一存档。

## Shipping 构建与验收

准备好本机 UE 资产和 Windows .NET Framework 4.x 编译器。运行 `make release-build` 和 `make release-package`。两者分别调用 `ue-package` 与 `ue-release` 的 Shipping 配置，输出到 `dist/UE-Preview`。单独运行 `make release-check` 复核压缩包 SHA256、目录、启动程序、Shipping 可执行文件和运行时清单。此流程不上传、不签名。底层宿主验证可运行 `make ue-package-host UE_CLIENT=dist/UE-Preview/Windows`。自动剧情录制、调试和长测使用 Development 包，Shipping 通过实际玩家入口复验。

## Development 构建与验收

在项目 PowerShell 中执行以下命令。先按项目流程准备 UE 角色和场景，构建需要 UE、uv 和 Git。打包从锁文件创建临时依赖环境，仅将应用、叙事场景、选定工具、解释器和生产依赖加入清单。启用依赖组是为了取得后端所需的 MCP 类型，未打包 Claude Agent SDK。应用使用本机回环随机端口、临时口令、启发式后端和 SQLite，不读取开发数据库。

```powershell
. ./scripts/dev-env.ps1
make ue-package
make ue-package-host
make ue-package-play UE_DISPLAY=1600x900 UE_QUALITY=high UE_FPS=60
make ue-package-test
make ue-release
```

- `ue-package-host` 启动包内 Python，临时建档并校验四种身份。第二个进程重新打开同一数据库，核对世界 ID、人数、时间步和身份视图。该检查也在打包和发行时运行。
- `ue-package-play` 启动实际游戏并保留存档。分辨率可选 1280x720、1600x900、1920x1080。画质可选 low、medium、high、epic，帧率上限可选 30、60。默认为 1280x720、medium、60。设置按本次启动生效。
- `make ue-package-soak DURATION=1800` 用 30 人临时存档无录制运行 30 分钟，写入 `performance.json`。退出后另起进程核对存档。
- `ue-package-test` 使用独立临时存档和原生菜单演示。检查建档、角色切换、动作、返回、暂停和跨进程读档。录制要求 FFmpeg、ffprobe 和 NVENC，参见[原生录制说明](UE_HUD_RECORDING.md)。演示限制到 30 FPS。运行日志在用户目录下的 `Saved/Automation/runs/<ID>`，检查 `events.jsonl` 中的 `play.performance` 和合并的 `Showcase.mp4`。游戏帧时间包含启动后采样及退出前的长帧，不能据此推算视频采集率。
- 无录制环境可分别使用 `Play.cmd --check menu` 和 `Play.cmd --check live` 检查菜单和游玩。这两项不涵盖演示中的完整身份切换。
- 验证其他解压目录可以传入 `UE_CLIENT=E:/path/TrumanWorld`。以上三个运行目标使用包内脚本。主线脚本有修改时，要先重新生成发行内容。运行中不需要 UE_ROOT。
- 宿主在独立进程中把 `play.stage(name, **opts)` 指向打包客户端，复用 `play.game(api, password, ...)`、快照菜单、PlayerBridge 和 HUD 合片。角色选择、权限和暂停逻辑由共享 play.py 负责。
