#include "Async/Async.h"
#include "Engine/GameEngine.h"
#include "Containers/Ticker.h"
#include "FrameGrabber.h"
#include "ImageUtils.h"
#include "Misc/FileHelper.h"
#include "HAL/PlatformProcess.h"
#include "Misc/CoreDelegates.h"
#include "Slate/SceneViewport.h"
#if PLATFORM_WINDOWS
#include "Windows/WindowsHWrapper.h"
#endif

#if !UE_BUILD_SHIPPING
namespace
{
struct FHudRecording
{
    TUniquePtr<FFrameGrabber> Grabber;
    FProcHandle Encoder;
    void *Input = nullptr;
    TFuture<bool> Write;
    FDelegateHandle Tick;
    int32 Written = 0, Dropped = 0, Pending = 0;
    double Next = 0, Started = 0, Previous = 0, Worst = 0;
    int32 RenderFrames = 0, SlowFrames = 0;
    FString Driver, Run;
    FIntPoint Dimensions;
    int32 FPS = 30;
    bool Ready = false;

    bool Open(const FString &Directory, TSharedRef<FSceneViewport> View)
    {
        const FString Exe = FPlatformMisc::GetEnvironmentVariable(TEXT("TW_FFMPEG"));
        const FString Output = Directory / TEXT("HUD.mp4");
        if (FPaths::IsRelative(Exe) || !FPaths::FileExists(Exe) || FPaths::FileExists(Output))
        {
            UE_LOG(LogTemp, Error, TEXT("TW_HUD_RECORD_FAILED reason=path encoder=%d exists=%d"),
                FPaths::FileExists(Exe), FPaths::FileExists(Output));
            return false;
        }
        const FIntPoint Size = View->GetSizeXY();
        if (Size.X < 2 || Size.Y < 2)
            return false;
        Dimensions = Size;
        Run = FPaths::GetCleanFilename(Directory);
        if (FParse::Param(FCommandLine::Get(), TEXT("TWPlaytest")) &&
            FParse::Param(FCommandLine::Get(), TEXT("RenderOffscreen")))
            Driver = FPlatformMisc::GetEnvironmentVariable(TEXT("TW_PLAYTEST_DIR"));
        if (FParse::Param(FCommandLine::Get(), TEXT("TWRecord60"))) FPS = 60;
        void *Read = nullptr;
#if PLATFORM_WINDOWS
        // A raw 1080p frame is 8 MiB. Avoid a kernel handoff for each small default pipe buffer.
        SECURITY_ATTRIBUTES Attr{sizeof(SECURITY_ATTRIBUTES), nullptr, 1};
        if (!::CreatePipe(&Read, &Input, &Attr, 8 * 1024 * 1024))
            return false;
        if (!::SetHandleInformation(Input, HANDLE_FLAG_INHERIT, 0))
        {
            FPlatformProcess::ClosePipe(Read, Input);
            return false;
        }
#else
        if (!FPlatformProcess::CreatePipe(Read, Input, true))
            return false;
#endif
        const FString Args = FString::Printf(
            TEXT("-hide_banner -loglevel error -nostdin -n -f rawvideo -pix_fmt bgra -s %dx%d ")
            TEXT("-filter_threads 2 -probesize 32 -analyzeduration 1 -framerate %d -use_wallclock_as_timestamps 1 -i pipe:0 -an -r %d -fps_mode cfr ")
            TEXT("-vf pad=ceil(iw/2)*2:ceil(ih/2)*2 -c:v h264_nvenc -preset p4 -cq 16 ")
            TEXT("-pix_fmt yuv420p -movflags +faststart \"%s\""), Size.X, Size.Y, FPS, FPS, *Output);
        Encoder = FPlatformProcess::CreateProc(*Exe, *Args, false, true, true, nullptr, 0, nullptr, nullptr, Read);
        FPlatformProcess::ClosePipe(Read, nullptr);
        if (!Encoder.IsValid())
        {
            FPlatformProcess::ClosePipe(nullptr, Input);
            return false;
        }
        Grabber = MakeUnique<FFrameGrabber>(View, Size);
        Started = Previous = FPlatformTime::Seconds();
        Grabber->StartCapturingFrames();
        UE_LOG(LogTemp, Display, TEXT("TW_HUD_RECORD_START width=%d height=%d"), Size.X, Size.Y);
        return true;
    }

    void Pump()
    {
        const double Stamp = FPlatformTime::Seconds();
        const double Interval = Stamp - Previous;
        Previous = Stamp;
        Worst = FMath::Max(Worst, Interval);
        ++RenderFrames;
        if (Interval > .05) ++SlowFrames;
        auto Frames = Grabber->GetCapturedFrames();
        if (!Driver.IsEmpty() && !Frames.IsEmpty() && Written >= 4)
        {
            if (!Ready)
                Ready = FFileHelper::SaveStringToFile(Run, *(Driver / TEXT("window")),
                    FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
            const FString Request = Driver / TEXT("capture");
            if (IFileManager::Get().FileExists(*Request))
            {
                auto& Buffer = Frames.Last().ColorBuffer;
                for (auto& Pixel : Buffer) Pixel.A = 255;
                TArray64<uint8> Image;
                FImageUtils::PNGCompressImageArray(Dimensions.X, Dimensions.Y, Buffer, Image);
                if (!Image.IsEmpty() && FFileHelper::SaveArrayToFile(Image, *(Driver / TEXT("latest.png"))))
                    IFileManager::Get().Delete(*Request);
            }
        }
        if (Write.IsValid() && Write.IsReady())
        {
            if (!Write.Consume())
            {
                UE_LOG(LogTemp, Error, TEXT("TW_HUD_RECORD_FAILED reason=encoder"));
                FCoreDelegates::OnBeginFrame.Remove(Tick);
                return;
            }
            ++Written;
        }
        // Keep one pipe write in flight. Encoder backpressure must never stall gameplay.
        Pending -= Frames.Num();
        Dropped += Frames.Num();
        if (!Frames.IsEmpty() && !Write.IsValid())
        {
            --Dropped;
            Write = Async(EAsyncExecution::ThreadPool, [Pipe = Input, Pixels = MoveTemp(Frames.Last().ColorBuffer)] {
                int32 Bytes = 0;
                const int32 Size = Pixels.Num() * sizeof(FColor);
                return FPlatformProcess::WritePipe(Pipe, reinterpret_cast<const uint8*>(Pixels.GetData()), Size, &Bytes)
                    && Bytes == Size;
            });
        }
        const double Now = FPlatformTime::Seconds();
        if (Now >= Next && Pending < 3)
        {
            ++Pending;
            Grabber->CaptureThisFrame(nullptr);
            Next = FMath::Max(Now + .001, Next + 1. / FPS);
        }
    }

    void Finish()
    {
        FCoreDelegates::OnBeginFrame.Remove(Tick);
        if (!Driver.IsEmpty()) IFileManager::Get().Delete(*(Driver / TEXT("window")));
        Grabber->StopCapturingFrames();
        FlushRenderingCommands();
        Grabber->Shutdown();
        Grabber.Reset();
        if (Write.IsValid() && Write.Consume())
            ++Written;
        FPlatformProcess::ClosePipe(nullptr, Input);
        FPlatformProcess::WaitForProc(Encoder);
        int32 Code = -1;
        FPlatformProcess::GetProcReturnCode(Encoder, &Code);
        FPlatformProcess::CloseProc(Encoder);
        if (Code == 0 && Written > 0)
        {
            const double Seconds = FMath::Max(.001, Previous - Started);
            UE_LOG(LogTemp, Display, TEXT("TW_HUD_RECORD_DONE frames=%d dropped=%d seconds=%.3f game_fps=%.2f capture_fps=%.2f over_50ms=%d worst_ms=%.2f"),
                Written, Dropped, Seconds, RenderFrames / Seconds, Written / Seconds, SlowFrames, Worst * 1000.);
        }
        else
        {
            UE_LOG(LogTemp, Error, TEXT("TW_HUD_RECORD_FAILED exit=%d frames=%d"), Code, Written);
        }
    }
};
}

void StartHudRecording(const FString &Directory)
{
    // Offscreen game startup can enter StartPlay before Slate lays out its viewport.
    FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateLambda([Directory, Attempts = 0](float) mutable {
        UGameEngine *Game = Cast<UGameEngine>(GEngine);
        if (!Game || !Game->SceneViewport || Game->SceneViewport->GetSizeXY().GetMin() < 2 || Attempts < 2)
        {
            if (++Attempts < 120)
                return true;
            UE_LOG(LogTemp, Error, TEXT("TW_HUD_RECORD_FAILED reason=viewport"));
            return false;
        }
        auto Capture = MakeShared<FHudRecording>();
        if (Directory.IsEmpty() || !Capture->Open(Directory, Game->SceneViewport.ToSharedRef()))
        {
            UE_LOG(LogTemp, Error, TEXT("TW_HUD_RECORD_FAILED reason=setup"));
            return false;
        }
        Capture->Tick = FCoreDelegates::OnBeginFrame.AddSP(Capture, &FHudRecording::Pump);
        FCoreDelegates::OnEnginePreExit.AddLambda([Capture] { Capture->Finish(); });
        return false;
    }));
}
#endif
