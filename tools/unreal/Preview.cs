using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using System.Threading;

class Preview {
    [STAThread]
    static int Main() {
        bool first;
        using (var mutex = new Mutex(true, @"Local\TrumanWorldPreview", out first)) {
            if (!first) {
                MessageBox.Show("小镇已在运行。请切换到游戏窗口，或等待上次退出完成。", "Truman World");
                return 1;
            }
            try {
                var dir = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "Runtime");
                var script = @"Client\tools\unreal\preview.py";
                if (!File.Exists(Path.Combine(dir, script))) throw new FileNotFoundException();
                var start = new ProcessStartInfo(Path.Combine(dir, @"Client\Python\pythonw.exe"),
                    "-EsSB -X utf8 " + script) {WorkingDirectory=dir,UseShellExecute=false};
                using (var host=Process.Start(start)) {
                    host.WaitForExit();
                    if (host.ExitCode==0) return 0;
                }
            } catch (Exception) {}
            MessageBox.Show("启动程序不可用。请完整解压发行包，保留 Runtime 文件夹。", "Truman World");
            return 1;
        }
    }
}
