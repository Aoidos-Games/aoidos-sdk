# 合成测试片源

所有片源均由 FFmpeg 的 `testsrc2` 与 `sine` 合成，不包含外部媒体素材。AV1 MP4/Matroska 用于 8/10 位软件解码、EOF 和 Seek 检查；MPEG-TS 片源用于时间线归一化、Seek、独立音视频读取游标和解码器尾帧 drain 检查。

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

偏移时间线片源为 64×48、4 fps、3 秒，带 48 kHz AAC 音频。TS 容器时间戳从约 61.38 秒开始；音频与视频共用格式起点，视频首帧相对音频约晚 21 ms。

```sh
ffmpeg -hide_banner -loglevel error \
    -f lavfi -i 'testsrc2=size=64x48:rate=4:duration=3' \
    -f lavfi -i 'sine=frequency=440:sample_rate=48000:duration=3' \
    -map 0:v -map 1:a -c:v mpeg2video -g 4 -bf 0 -q:v 5 \
    -c:a aac -b:a 64k -output_ts_offset 60 -f mpegts -y offset-timeline.ts
```

独立游标片源为 64×48、25 fps、32 秒，共 800 个带 B 帧的 MPEG-2 视频帧，并含 48 kHz AAC 音频。烟测分别在视频先读完和音频先读完后比较剩余轨道与新解码器的单轨读取数量及 PCM 样本数。

```sh
ffmpeg -hide_banner -loglevel error \
    -f lavfi -i 'testsrc2=size=64x48:rate=25:duration=32' \
    -f lavfi -i 'sine=frequency=440:sample_rate=48000:duration=32' \
    -map 0:v -map 1:a -c:v mpeg2video -g 25 -bf 2 \
    -b:v 30k -maxrate 30k -bufsize 60k -c:a aac -b:a 16k \
    -shortest -f mpegts -y independent-cursors.ts
```
