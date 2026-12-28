# UE 原生 HUD 实时录制

## 录制完整演示

在已导入资产的 Windows 开发机运行 `make ue-showcase`。命令增量编译，创建独立的临时世界，验证导演干预、楚门调查与步行、中文交谈、分享笔记、确认次日赴约、接管收信居民、拿取咖啡豆、冲泡、坐下、饮用、进店成交、暂停恢复、切换观察者及返回导演工作台调整天气和速度。默认从 PATH 查找 FFmpeg，也支持 `TW_FFMPEG` 指定实际路径。需要 NVENC 和同目录的 ffprobe。

`make ue-showcase` 默认 2560×1440、Epic、30 FPS。`make ue-playtest` 默认 1920×1080、High、30 FPS。两者默认使用 GPU 离屏渲染，内部画面比例 100%。例如 `make ue-showcase RESOLUTION=1920x1080 QUALITY=high FPS=60`。分辨率可选 1280x720、1600x900、1920x1080、2560x1440、3840x2160，画质可选 low、medium、high、epic，帧率可选 30、60。输出帧率包含补帧，实际性能看帧耗时和 TW_HUD_RECORD_DONE。

两个运行目录各保留 `HUD.mp4`。成片位于 `unreal/TrumanWorldUE/Saved/Automation/runs/<小镇运行 ID>/Showcase.mp4`，无音频。输出前完成拼接、全片解码与帧数核对。复用已有原片可执行 `make ue-video MENU_ID=<菜单运行 ID> RUN_ID=<小镇运行 ID>`，成功后替换该次运行的成片。

`make ue-record DURATION=120 OUTPUT=build/live.mp4` 走打包客户端的定时录制，要求已有 Win64 包和未占用的输出文件名。编排的多身份 HUD 演示使用上述 showcase 命令。

## 底层采集参数

在 Windows UE 5.9 Development 游戏进程中使用 `-TWRecordHUD`。需要支持 H.264 NVENC 的 FFmpeg，指定实际可执行文件。以下是本机验证过的路径。

```powershell
$env:TW_FFMPEG = "C:/ProgramData/chocolatey/lib/ffmpeg/tools/ffmpeg/bin/ffmpeg.exe"
```

在现有菜单或游玩启动命令中保留场景参数和唯一的 `-TWEvidence=<运行ID>`，加上以下参数。已有同名参数时替换原值。

```text
-game -RenderOffscreen -TWRecordHUD -windowed -ResX=1280 -ResY=720 -ForceRes -ExecCmds="t.MaxFPS 30"
```

性能工作树并行验证时使用 `-ModelContextProtocolPort=18037` 和主工作树的 `UE-ZenDataPath`。单独验证菜单用 `-TWDirector -TWSnapshot -TWMenu -TWMenuCheck -TWHour=16`，需要运行目录中的 scene.json。游玩验证用 `-TWDirector -TWLive -TWFrameTimes`，需要外部进程持续提供快照并发出结束信号。避免同时开启 `-TWFilm` 或固定步长。

录制器等视口完成布局才开始采集。日志应依次出现 `TW_HUD_RECORD_START` 和 `TW_HUD_RECORD_DONE`。正常退出以便 FFmpeg 封装 MP4，强制结束可能损坏成片。每个进程使用新的运行目录，已有 HUD.mp4 时拒绝覆盖。游戏窗口画面包含原生 HUD，无桌面和音频。菜单和游戏分进程时需分别录制。

```powershell
$movie = "unreal/TrumanWorldUE/Saved/Automation/runs/$runId/HUD.mp4"
ffprobe -v error -show_entries stream=width,height,r_frame_rate,duration,nb_frames $movie
ffmpeg -v error -i $movie -f null -
```

## 30 人对照

UE 5.9 UnrealEditor-Cmd.exe 离屏游戏，Core Ultra 9 185H、RTX 4060 Laptop、32 GB，1280×720。使用同四份快照、30 个独立网格和 540 个动画资源，其他窗口并行开发。每组一次短测。游戏帧时间取 TW_FRAME_TIME，跳过前五个间隔，截到 TW_LIVE_DONE 前，排除退出截图。

| 方式 | 游戏 FPS | P95 帧时间 | 实际采集或送编码速率 |
| --- | ---: | ---: | ---: |
| 上限 30，关闭录制 | 29.78 | 36.11 ms | — |
| 上限 30，TWFilm | 4.31 | 273.42 ms | 4.31 张 PNG/秒 |
| 上限 30，TWRecordHUD | 29.59 | 36.55 ms | 29.20 帧/秒 |
| 上限 60，关闭录制 | 58.77 | 19.97 ms | — |

PNG 取 63 张文件完成时间。HUD 成片 14.93 秒，收到 436 帧，录制器报告丢弃 5 帧。编码器按墙钟时间输出 448 帧恒定 30 FPS，可能补帧。解码缩至 320×180 灰度检查，447 对相邻帧中 7 对平均绝对像素差小于 0.01，无完全相等对。压缩会影响差值，不能据此认定所有帧都是独立采样。游戏最长帧仍达 184 ms，四组均未记录路径阻塞或位置漂移。

菜单单独通过 TW_MENU_OK，11.87 秒，308 帧输入、356 帧输出。自动化截图会阻塞，静态菜单也会出现相似画面。这里未覆盖打包客户端、长时间录制或主线菜单到游玩的连续流程。
