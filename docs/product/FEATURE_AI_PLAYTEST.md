# AI 玩家试玩

目标是测出玩家能否发现操作、理解反馈并完成目标。保留失败局，用同一任务对比版本。固定路线继续用 `make ue-showcase` 检查机制，不计入盲玩成功率。

| 阶段 | 负责人 | 交付 |
|---|---|---|
| A1 | 主线 | Win64 正式客户端、独立用户目录、窗口截图和鼠标键盘 |
| A2 | 主线 | 原速窗口录制、动作时间、每步截图 |
| A3 | 主线与智能体 | 新手、社交、导演三个独立玩家，按画面逐步决策 |
| A4 | 性能窗口 | 讲解字幕、解说录像、关键原速片段及解码检查 |
| A5 | 智能体窗口 | 核对日志、卡点、单局报告、批次及版本对比 |
| A6 | 主线 | Make 入口、串行调度、超时退出与回归 |

每局只提供任务和当前窗口画面。玩家不读源码、答案、日志或存档，不直接调用 Play API。只记录观察到的现象与操作目的，不记录内部推理、剪贴板和输入正文。录像可能包含玩家可见的对话。连续 15 步无进展或时间耗尽时标记未完成。复核者在结束后对账，区分玩家声称完成和实际日志证据。

## 文件约定 INT-023

每局目录 `build/automation/playtests/<run>/`。UTF-8，时间均为从录制起算的实录秒数。manifest.json 含 run、profile（newcomer/social/director）、goal、version、status（recording/completed/interrupted）、outcome（success/blocked/timeout）、duration。actions.jsonl 每行含 step、time、action、可选 x/y、截图相对路径 screenshot。observations.jsonl 每行含 step、time、type（explore/discovery/attempt/confusion/blocked）、text（中文短评）。events.jsonl 汇总本局原始 UE 宿主事件，保留原字段。gameplay.mp4 为 1280×720 原速无声。postprocess 依次生成 commentary.mp4、subtitles.srt、timeline.json、report.md。存档隔离于 build/temp，结束后清理。每轮批次单独归档。

## 开一局

在 Win64 交互桌面运行，准备 FFmpeg、ffprobe 和已通过 `make release-package` 的当前版本 ZIP。关闭已有试玩客户端。运行期间会移动鼠标并激活游戏窗口，不要同时操作桌面。只采集本局游戏与启动器窗口，录制 1280×720、15 FPS。外部玩家负责决策，Make 本身不会请求模型服务。

- `make ue-playtest RUN=first PROFILE=newcomer` 启动单局，保留此终端。
- `make ue-playtest-suite RUN=bay` 按 newcomer、social、director 顺序运行。每局交给独立玩家，依次使用 `bay-newcomer`、`bay-social`、`bay-director`。开局前告知对应目标。每局结束才启动下一局。
- 另一终端用 PowerShell 将单步 JSON 从标准输入传入。只把返回的截图提供给玩家，动作由玩家自己选择。

```powershell
'{"action":"observe","type":"explore","text":"我想先看看有哪些选择。"}' | make -s ue-playtest-step RUN=first
```

`observe` 等待游戏窗口，`wait` 等 3 秒。截图原点在左上，`click` 和 `move` 传整数 x、y，`scroll` 另传非零整数 delta（±1 至 ±5）。`key` 的 key 为小写字母、数字、enter、esc、tab、space 或 backspace。`type` 的 value 是玩家输入，最多 120 字。加载期间收到 retry 时先观察。所有动作同时传 type 和 text，记录本步操作前的短评，新发现标为 discovery。用 success 或 blocked 主动结束。每局最多 600 秒、50 步，连续 15 步无 discovery 停止。未连接玩家也会计时。

## 复核

批次结束后自动生成各局视频、单局报告及批次 Markdown。用 `make ue-playtest-report RUN=first` 从原片重新生成单局产物，`make ue-playtest-summary RUN=compare` 跨版本汇总。解说采用文字字幕，关键片段保留原速。首次探索用于寻找卡点，固定回归用 `make ue-showcase`，修复后另开新局复测。窗口截图体现游戏窗口内容，无法验证其他程序遮挡。录制中断时先检查 manifest 和原片，再用新批次名重试。
