using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Threading;
using System.Text;

class PlaytestWindow {
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc callback, IntPtr l);
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int p);
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr dest, uint flags);
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h, out Rectangle rect);
    [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr h, ref Point pt);
    [DllImport("user32.dll", EntryPoint="PostMessageW", ExactSpelling=true)] static extern bool PostMessage(IntPtr h,int msg,IntPtr a,IntPtr b);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x,int y);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h,IntPtr insert,int x,int y,int w,int z,int flags);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr h,int command);
    static HashSet<int> pids=new HashSet<int>();
    static string root;
    static IntPtr window;
    static Rectangle rect;
    static int Width,Height,FPS;

    static void Scan(){
        pids.Clear();
        foreach(var n in new string[]{"pythonw","TrumanWorldUE-Win64-Shipping","TrumanWorldUE"}) {
            foreach(var p in Process.GetProcessesByName(n)) {
                try{ if(p.MainModule.FileName.StartsWith(root,StringComparison.OrdinalIgnoreCase))pids.Add(p.Id);}catch{}
                p.Dispose();
            }
        }
    }
    static bool Find(IntPtr h, IntPtr l){
        int p;GetWindowThreadProcessId(h,out p);
        if(!pids.Contains(p) || !IsWindowVisible(h)) return true;
        if(IsIconic(h)) {
            ShowWindowAsync(h,9);
            return true;
        }
        Rectangle r;
        if(GetClientRect(h,out r)&&r.Width>=220&&window==IntPtr.Zero){
            window=h;rect=r;
        }
        return true;
    }
    static void Grab(Bitmap image){
        using(var draw=Graphics.FromImage(image)){
            draw.Clear(Color.FromArgb(16,46,53));
            if(window==IntPtr.Zero)return;
            using(var b=new Bitmap(rect.Width,rect.Height,PixelFormat.Format32bppRgb)){
                using(var g=Graphics.FromImage(b)){
                    var dc=g.GetHdc();
                    PrintWindow(window,dc,3);
                    g.ReleaseHdc(dc);
                }
                double f=Math.Min(1.0,Math.Min((double)Width/rect.Width,(double)Height/rect.Height));
                int w=(int)(rect.Width*f),h=(int)(rect.Height*f);
                draw.DrawImage(b,(Width-w)/2,(Height-h)/2,w,h);
            }
        }
    }
    static void Send(int msg, int value, int position) {
        int pid;
        GetWindowThreadProcessId(window, out pid);
        if (!pids.Contains(pid) || !PostMessage(window,msg,(IntPtr)value,(IntPtr)position))
            throw new IOException("Lost playtest window");
    }

    static void Act(string[] parts) {
        SetWindowPos(window,(IntPtr)(-1),0,0,0,0,3);
        try {
            SetForegroundWindow(window);
            Thread.Sleep(100);
            switch(parts[0]) {
                case "key":
                    int key = int.Parse(parts[1]);
                    Send(256,key,1);
                    Thread.Sleep(100);
                    Send(257,key,unchecked((int)0xC0000001));
                    break;
                case "type":
                    foreach(char ch in Encoding.UTF8.GetString(Convert.FromBase64String(parts[1])))
                        Send(258,ch,1);
                    break;
                case "click":
                case "move":
                case "scroll":
                    int x=int.Parse(parts[1]), y=int.Parse(parts[2]);
                    var pt=new Point(x,y);
                    ClientToScreen(window,ref pt);
                    SetCursorPos(pt.X,pt.Y);
                    int pos=y*65536+x;
                    Send(512,0,pos);
                    Thread.Sleep(80);
                    if(parts[0]=="click") {
                        Send(513,1,pos);
                        Thread.Sleep(80);
                        Send(514,0,pos);
                    } else if(parts[0]=="scroll") {
                        Send(522,int.Parse(parts[3])*120*65536,(pt.Y<<16)|(pt.X&65535));
                    }
                    break;
                default: throw new InvalidDataException("Unknown player input");
            }
        } finally {
            SetWindowPos(window,(IntPtr)(-2),0,0,0,0,19);
        }
    }

    // Only enumerate processes in this temporary extraction. Never record the desktop.
    static int Main(string[] a) {
        Width=int.Parse(a[3]); Height=int.Parse(a[4]); FPS=int.Parse(a[5]);
        root=Path.GetFullPath(a[0])+Path.DirectorySeparatorChar;
        string dir=Path.GetFullPath(a[1]);
        string command=dir+"/input", latest=dir+"/latest.png";
        string options="-v error -n -f rawvideo -pixel_format bgra -video_size " + Width + "x" + Height + " "+
            "-framerate "+FPS+" -i pipe:0 -an -c:v libx264 -preset veryfast -crf 16 "+
            "-pix_fmt yuv420p -movflags +faststart \""+dir+"/gameplay.mp4\"";
        Console.InputEncoding=new UTF8Encoding(false);
        var config=new ProcessStartInfo(a[2],options) {
            UseShellExecute=false, RedirectStandardInput=true, CreateNoWindow=true
        };
        using(var ff=Process.Start(config))
        using(var frame=new Bitmap(Width,Height,PixelFormat.Format32bppRgb)) {
            var buffer=new byte[Width*Height*4];
            var clock=Stopwatch.StartNew();
            int count=0,last=-1,close=-1,attempt=-1;
            using(var app=Process.Start(new ProcessStartInfo(root+"TrumanWorld.exe"){
                UseShellExecute=false, WorkingDirectory=root
            })) {
                try {
                    while(!app.HasExited) {
                        int now=(int)(clock.Elapsed.TotalMilliseconds*FPS/1000);
                        if(now<count){Thread.Sleep(5);continue;}
                        int s=now/FPS;
                        if(s!=last){Scan();last=s;}
                        window=IntPtr.Zero;
                        rect=Rectangle.Empty;
                        EnumWindows(Find,IntPtr.Zero);
                        bool game=rect.Width==Width && rect.Height==Height;
                        if(File.Exists(dir+"/stop") || s>=660) {
                            if(close<0) close=s;
                            if(game && s>=attempt) { Send(16,0,0); attempt=s+5; }
                            if(s-close>45) throw new TimeoutException("Game did not close");
                        } else if(game && File.Exists(command)) {
                            string[] input=File.ReadAllText(command).Split(' ');
                            Act(input);
                            File.Delete(command);
                        }
                        Grab(frame);
                        if(File.Exists(dir+"/capture")) {
                            frame.Save(latest,ImageFormat.Png);
                            File.Delete(dir+"/capture");
                        }
                        if(now/6 != (count-1)/6 || count==0)
                            File.WriteAllText(dir+"/window", game ? "ready" : "loading");
                        var data=frame.LockBits(new Rectangle(0,0,Width,Height),ImageLockMode.ReadOnly,frame.PixelFormat);
                        Marshal.Copy(data.Scan0,buffer,0,buffer.Length);
                        frame.UnlockBits(data);
                        while(count<=now) {
                            ff.StandardInput.BaseStream.Write(buffer,0,buffer.Length);
                            count++;
                        }
                    }
                } finally {
                    // On a preview error a modal dialog may keep this isolated launch alive.
                    if (!app.HasExited) {
                        var kill=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"taskkill.exe"),
                            "/PID "+app.Id+" /T /F") { UseShellExecute=false, CreateNoWindow=true };
                        using(var cleanup=Process.Start(kill)) cleanup.WaitForExit(5000);
                    }
                    ff.StandardInput.BaseStream.Close();
                    ff.WaitForExit();
                }
                return app.ExitCode!=0 ? app.ExitCode : ff.ExitCode;
            }
        }
    }
}
