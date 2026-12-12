# AV1 合成测试片源

MP4 和 Matroska 片源由 FFmpeg 的 `testsrc2` 合成，不包含外部媒体素材。每段 64×48、4 fps、共 8 帧，0 秒和 1 秒均为关键帧。8 位片源为 `yuv420p`，10 位片源为 `yuv420p10le`。

```sh
for depth in 8 10; do
    format=yuv420p
    extension=mp4
    if test "$depth" = 10; then format=yuv420p10le; extension=mkv; fi
    ffmpeg -hide_banner -loglevel error -f lavfi -i 'testsrc2=size=64x48:rate=4:duration=2' \
        -an -c:v libaom-av1 -cpu-used 8 -crf 30 -g 4 -pix_fmt "$format" \
        -map_metadata -1 -fflags +bitexact -flags:v +bitexact "av1-${depth}bit.$extension"
done
```
