#ifndef AOIDOS_FFMPEG_BRIDGE_H
#define AOIDOS_FFMPEG_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32) || defined(__CYGWIN__)
#  if defined(AOIDOS_MEDIA_BRIDGE_EXPORTS)
#    define AOIDOS_MEDIA_API __declspec(dllexport)
#  else
#    define AOIDOS_MEDIA_API __declspec(dllimport)
#  endif
#else
#  define AOIDOS_MEDIA_API __attribute__((visibility("default")))
#endif

#define AOIDOS_MEDIA_BRIDGE_ABI 1

#define AOIDOS_DEMUX_ROLE_PLAYBACK 0
#define AOIDOS_DEMUX_ROLE_AI_PREFETCH 1

typedef struct AoidosDecoder AoidosDecoder;

typedef struct AoidosMediaInfo {
    int64_t duration_us;
    uint32_t video_width;
    uint32_t video_height;
    int32_t video_stream_index;
    uint32_t audio_sample_rate;
    uint16_t audio_channels;
    uint16_t reserved;
    int32_t audio_stream_index;
    char video_codec[32];
    char audio_codec[32];
} AoidosMediaInfo;

typedef struct AoidosVideoFrame {
    int64_t pts_us;
    uint32_t width;
    uint32_t height;
    uint32_t stride;
    uint8_t *rgba_data;
    size_t rgba_len;
} AoidosVideoFrame;

typedef struct AoidosAudioChunk {
    int64_t pts_us;
    uint32_t sample_rate;
    uint16_t channels;
    uint16_t reserved;
    float *samples;
    size_t sample_count;
} AoidosAudioChunk;

/* 核验运行时动态链接的 FFmpeg 严格为 LGPL 且无 GPL/nonfree 开关；返回 0 表示通过。 */
AOIDOS_MEDIA_API int32_t aoidos_ffmpeg_verify_lgpl(void);

/* 打开本地媒体文件；role 为 AOIDOS_DEMUX_ROLE_PLAYBACK(0) 或 AOIDOS_DEMUX_ROLE_AI_PREFETCH(1)。 */
AOIDOS_MEDIA_API int32_t aoidos_decoder_open(
    const char *path,
    int32_t role,
    AoidosDecoder **out_decoder
);

/* 获取容器探测后的音视频流元数据。 */
AOIDOS_MEDIA_API int32_t aoidos_decoder_get_info(
    const AoidosDecoder *dec,
    AoidosMediaInfo *out_info
);

/* 解码下一帧 RGBA8 视频帧，pts_us 相对于容器起点。返回 1 表示成功，0 表示 EOF，负数表示错误。 */
AOIDOS_MEDIA_API int32_t aoidos_decoder_next_video(
    AoidosDecoder *dec,
    AoidosVideoFrame *out_frame
);

/* 解码下一块交错 f32 PCM 音频，pts_us 相对于容器起点。返回 1 表示成功，0 表示 EOF，负数表示错误。 */
AOIDOS_MEDIA_API int32_t aoidos_decoder_next_audio(
    AoidosDecoder *dec,
    AoidosAudioChunk *out_chunk
);

/* 定位至从容器起点计时的微秒位置并清空解码缓冲，返回 0 表示成功。 */
AOIDOS_MEDIA_API int32_t aoidos_decoder_seek(
    AoidosDecoder *dec,
    int64_t target_us
);

/* 释放由 aoidos_decoder_next_video 分配的像素缓冲区。 */
AOIDOS_MEDIA_API void aoidos_video_frame_free(AoidosVideoFrame *frame);

/* 释放由 aoidos_decoder_next_audio 分配的音频缓冲区。 */
AOIDOS_MEDIA_API void aoidos_audio_chunk_free(AoidosAudioChunk *chunk);

/* 关闭并释放解码器实例。 */
AOIDOS_MEDIA_API void aoidos_decoder_close(AoidosDecoder *dec);

#ifdef __cplusplus
}
#endif

#endif /* AOIDOS_FFMPEG_BRIDGE_H */
