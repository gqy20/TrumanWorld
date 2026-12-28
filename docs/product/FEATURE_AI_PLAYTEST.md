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
