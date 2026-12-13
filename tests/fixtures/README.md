# Local video sample / 本地视频样本

The Homebrew install check extracts four distinct frames from a two-second synthetic pattern. Recreate it with FFmpeg using the command below.

Homebrew 安装测试从两秒合成测试图案中提取四张不同的帧。可用以下 FFmpeg 命令重新生成样本。

```sh
ffmpeg -f lavfi -i 'testsrc2=size=96x64:rate=12:duration=2' -c:v libx264 -crf 33 -g 6 -pix_fmt yuv420p -movflags +faststart pattern.mp4
```
