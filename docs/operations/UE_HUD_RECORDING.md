# P1 原生 HUD 录制交接

在 UE 5.9 Development 构建中，先设置 FFmpeg 实际可执行文件路径，再给现有游戏进程追加参数。

```powershell
$env:TW_FFMPEG = "C:/ProgramData/chocolatey/lib/ffmpeg/tools/ffmpeg/bin/ffmpeg.exe"
```

```text
-TWRecordHUD -TWEvidence=<本次唯一运行ID> -windowed -ResX=1280 -ResY=720 -ForceRes -ExecCmds="t.MaxFPS 30"
```

保留原有菜单、游玩和 `-game -RenderOffscreen` 参数。同一个进程内切换画面时保持同一运行 ID。不要混用逐帧 PNG 的 `-TWFilm` 或固定步长。预期输出是运行目录下的 `HUD.mp4`，正常退出后检查 `TW_HUD_RECORD_DONE` 和 ffprobe。使用原生窗口最终画面，包含 HUD，不录桌面、音频或其他窗口。已验证本机 FFmpeg 可用 h264_nvenc。等待 UE 端实测。
