# AI 玩家试玩

目标是测出玩家能否发现操作、理解反馈并完成目标。保留失败局，用同一任务对比版本。固定路线继续用 `make ue-showcase` 检查机制，不计入盲玩成功率。

| 阶段 | 负责人 | 交付 |
|---|---|---|
| A1 | 主线 | 独立存档、离屏 UE 画面与游戏内输入，另可验收 Shipping 窗口 |
| A2 | 主线 | 原速游戏录制、动作时间、每步截图 |
| A3 | 主线与智能体 | 新手、社交、导演三个独立玩家，按画面逐步决策 |
| A4 | 性能窗口 | 讲解字幕、解说录像、关键原速片段及解码检查 |
| A5 | 智能体窗口 | 核对日志、卡点、单局报告、批次及版本对比 |
| A6 | 主线 | Make 入口、串行调度、超时退出与回归 |

每局只提供任务和当前游戏画面。玩家不读源码、答案、日志或存档，不直接调用 Play API。只记录观察到的现象与操作目的，不记录内部推理、剪贴板和输入正文。录像可能包含玩家可见的对话。连续 15 步无进展或时间耗尽时标记未完成。复核者在结束后对账，区分玩家声称完成和实际日志证据。

## 文件约定 INT-023

每局目录 `build/automation/playtests/<run>/`。UTF-8，成片用 time 对齐字幕，离屏模式另存 wall_time（含进程切换），duration 为整局耗时。manifest.json 含 run、profile（newcomer/social/director）、goal、version、status（recording/completed/interrupted）、outcome（success/blocked/timeout）、duration。actions.jsonl 每行含 step、time、action、可选 x/y、截图相对路径 screenshot。observations.jsonl 每行含 step、time、type（explore/discovery/attempt/confusion/blocked）、text（中文短评）。events.jsonl 汇总本局原始 UE 宿主事件，保留原字段。gameplay.mp4 为原速无声录像。postprocess 依次生成 commentary.mp4、subtitles.srt、timeline.json、report.md。存档隔离于 build/temp，结束后清理。每轮批次单独归档。

## 开一局

默认在有 UE 和已导入资产的 Windows 开发机离屏运行，需要 FFmpeg、NVENC 和 ffprobe。玩家看原尺寸 PNG，按截图坐标操作。输入交给游戏的按钮、按键和聊天框，不激活窗口，不移动系统鼠标。录像从主菜单开始，拼接菜单和小镇两段，不计进程间无画面等待。默认 1920×1080、高画质、30 FPS，可用[录制参数](../operations/UE_HUD_RECORDING.md)覆盖。外部玩家负责决策，Make 本身不会请求模型服务。

显式加 `VISIBLE=1` 才会在交互桌面启动当前 Shipping ZIP，激活游戏窗口并使用系统键鼠，最高 1920×1080。需先 `make release-package`，关闭已有试玩客户端，运行期间避免操作桌面。离屏结果不能验证发行包、启动器、系统焦点或输入法。

- `make ue-playtest RUN=first PROFILE=newcomer` 启动单局，保留此终端。
- `make ue-playtest-suite RUN=bay` 按 newcomer、social、director 顺序运行。每局交给独立玩家，依次使用 `bay-newcomer`、`bay-social`、`bay-director`。开局前告知对应目标。每局结束才启动下一局。
- 另一终端用 PowerShell 将单步 JSON 从标准输入传入。只把返回的截图提供给玩家，动作由玩家自己选择。

```powershell
'{"action":"observe","type":"explore","text":"我想先看看有哪些选择。"}' | make -s ue-playtest-step RUN=first
```

`observe` 等待游戏画面，`wait` 等 3 秒。截图原点在左上，`click` 和 `move` 传整数 x、y，`scroll` 另传非零整数 delta（±1 至 ±5）。`key` 的 key 为小写字母、数字、enter、esc、tab、space 或 backspace。`type` 的 value 是玩家输入，最多 120 字。加载期间收到 retry 时先观察。所有动作同时传 type 和 text，记录本步操作前的短评，新发现标为 discovery。用 success 或 blocked 主动结束。每局最多 600 秒、50 步，连续 15 步无 discovery 停止。未连接玩家也会计时。

## 复核

批次结束后自动生成各局视频、单局报告及批次 Markdown。用 `make ue-playtest-report RUN=first` 从原片重新生成单局产物，`make ue-playtest-summary RUN=compare` 跨版本汇总。解说采用文字字幕，关键片段保留原速。首次探索用于寻找卡点，固定回归用 `make ue-showcase`，修复后另开新局复测。窗口截图体现游戏窗口内容，无法验证其他程序遮挡。录制中断时先检查 manifest 和原片，再用新批次名重试。
