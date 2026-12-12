/* aoidos_ffmpeg_bridge.c — 面向跨语言消费方的稳定纯 C99 FFmpeg LGPL 解码桥接层。 */

#include "aoidos_ffmpeg_bridge.h"

#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/avutil.h>
#include <libavutil/channel_layout.h>
#include <libavutil/error.h>
#include <libavutil/imgutils.h>
#include <libswresample/swresample.h>
#include <libswscale/swscale.h>

#include <stdlib.h>
#include <string.h>

struct AoidosDecoder {
    int32_t role;
    AVFormatContext *fmt_ctx;
    AVFormatContext *audio_fmt_ctx;
    int64_t timeline_origin_us;
    int32_t video_stream_idx;
    int32_t audio_stream_idx;
    AVCodecContext *video_ctx;
    AVCodecContext *audio_ctx;
    struct SwsContext *sws_ctx;
    SwrContext *swr_ctx;
    AVPacket *pkt;
    AVFrame *frame;
    int32_t video_eof;
    int32_t audio_eof;
    int32_t video_demux_eof;
    int32_t audio_demux_eof;
    int32_t seek_failed;
    AoidosMediaInfo info;
};

static void copy_codec_name(char dst[32], enum AVCodecID codec_id) {
    const char *name = avcodec_get_name(codec_id);
    if (name == NULL) {
        dst[0] = '\0';
        return;
    }
    size_t len = strlen(name);
    if (len >= 32) {
        len = 31;
    }
    memcpy(dst, name, len);
    dst[len] = '\0';
}

static int64_t saturating_add_i64(int64_t left, int64_t right) {
    if (right > 0 && left > INT64_MAX - right) {
        return INT64_MAX;
    }
    if (right < 0 && left < INT64_MIN - right) {
        return INT64_MIN;
    }
    return left + right;
}

static int64_t saturating_sub_i64(int64_t left, int64_t right) {
    if (right > 0 && left < INT64_MIN + right) {
        return INT64_MIN;
    }
    if (right < 0 && left > INT64_MAX + right) {
        return INT64_MAX;
    }
    return left - right;
}

static int64_t rescale_pts_to_us(int64_t pts, AVRational tb, int64_t origin_us) {
    if (pts == AV_NOPTS_VALUE) {
        return 0;
    }
    AVRational us_tb = {1, 1000000};
    int64_t pts_us = av_rescale_q(pts, tb, us_tb);
    if (pts_us == AV_NOPTS_VALUE) {
        return 0;
    }
    return saturating_sub_i64(pts_us, origin_us);
}

static int32_t open_format_context(const char *path, AVFormatContext **out_ctx) {
    *out_ctx = NULL;
    int32_t rc = avformat_open_input(out_ctx, path, NULL, NULL);
    if (rc < 0) {
        return rc;
    }
    rc = avformat_find_stream_info(*out_ctx, NULL);
    if (rc < 0) {
        avformat_close_input(out_ctx);
    }
    return rc;
}

static int32_t open_codec_for_stream(
    AVFormatContext *fmt_ctx,
    int32_t stream_idx,
    AVCodecContext **out_ctx
) {
    AVStream *stream = fmt_ctx->streams[stream_idx];
    enum AVCodecID codec_id = stream->codecpar->codec_id;
    /* 此 ABI 输出 CPU 像素缓冲区。FFmpeg 7.1 的原生 AV1 解码器需要硬件上下文。 */
    const AVCodec *codec = codec_id == AV_CODEC_ID_AV1
        ? avcodec_find_decoder_by_name("libdav1d")
        : avcodec_find_decoder(codec_id);
    if (codec == NULL) {
        return AVERROR_DECODER_NOT_FOUND;
    }
    AVCodecContext *ctx = avcodec_alloc_context3(codec);
    if (ctx == NULL) {
        return AVERROR(ENOMEM);
    }
    int32_t rc = avcodec_parameters_to_context(ctx, stream->codecpar);
    if (rc < 0) {
        avcodec_free_context(&ctx);
        return rc;
    }
    ctx->thread_count = 0;
    rc = avcodec_open2(ctx, codec, NULL);
    if (rc < 0) {
        avcodec_free_context(&ctx);
        return rc;
    }
    *out_ctx = ctx;
    return 0;
}

AOIDOS_MEDIA_API int32_t aoidos_ffmpeg_verify_lgpl(void) {
    const char *license = avutil_license();
    const char *config = avcodec_configuration();
    if (license == NULL || strstr(license, "LGPL") == NULL) {
        return -1;
    }
    if (config != NULL) {
        if (strstr(config, "--enable-gpl") != NULL || strstr(config, "--enable-nonfree") != NULL) {
            return -2;
        }
    }
    return 0;
}

AOIDOS_MEDIA_API int32_t aoidos_decoder_open(
    const char *path,
    int32_t role,
    AoidosDecoder **out_decoder
) {
    if (path == NULL || out_decoder == NULL) {
        return AVERROR(EINVAL);
    }
    *out_decoder = NULL;

    if (aoidos_ffmpeg_verify_lgpl() != 0) {
        return AVERROR(EPERM);
    }

    AoidosDecoder *dec = (AoidosDecoder *)calloc(1, sizeof(AoidosDecoder));
    if (dec == NULL) {
        return AVERROR(ENOMEM);
    }
    dec->role = role;
    dec->video_stream_idx = -1;
    dec->audio_stream_idx = -1;
    dec->info.video_stream_index = -1;
    dec->info.audio_stream_index = -1;

    int32_t rc = open_format_context(path, &dec->fmt_ctx);
    if (rc < 0) {
        aoidos_decoder_close(dec);
        return rc;
    }
    dec->timeline_origin_us = dec->fmt_ctx->start_time != AV_NOPTS_VALUE
        ? dec->fmt_ctx->start_time
        : 0;

    if (dec->fmt_ctx->duration != AV_NOPTS_VALUE && dec->fmt_ctx->duration > 0) {
        dec->info.duration_us = dec->fmt_ctx->duration;
    }

    int32_t v_idx = av_find_best_stream(dec->fmt_ctx, AVMEDIA_TYPE_VIDEO, -1, -1, NULL, 0);
    if (v_idx >= 0) {
        dec->video_stream_idx = v_idx;
        dec->info.video_stream_index = v_idx;
        AVCodecParameters *vp = dec->fmt_ctx->streams[v_idx]->codecpar;
        dec->info.video_width = vp->width > 0 ? (uint32_t)vp->width : 0;
        dec->info.video_height = vp->height > 0 ? (uint32_t)vp->height : 0;
        copy_codec_name(dec->info.video_codec, vp->codec_id);

        if (role == AOIDOS_DEMUX_ROLE_PLAYBACK) {
            rc = open_codec_for_stream(dec->fmt_ctx, v_idx, &dec->video_ctx);
            if (rc < 0) {
                aoidos_decoder_close(dec);
                return rc;
            }
        }
    }

    int32_t a_idx = av_find_best_stream(dec->fmt_ctx, AVMEDIA_TYPE_AUDIO, -1, -1, NULL, 0);
    if (a_idx >= 0) {
        dec->audio_stream_idx = a_idx;
        dec->info.audio_stream_index = a_idx;
        AVCodecParameters *ap = dec->fmt_ctx->streams[a_idx]->codecpar;
        dec->info.audio_sample_rate = ap->sample_rate > 0 ? (uint32_t)ap->sample_rate : 48000;
        dec->info.audio_channels = ap->ch_layout.nb_channels > 0
            ? (uint16_t)ap->ch_layout.nb_channels
            : 2;
        copy_codec_name(dec->info.audio_codec, ap->codec_id);

        rc = open_codec_for_stream(dec->fmt_ctx, a_idx, &dec->audio_ctx);
        if (rc < 0) {
            aoidos_decoder_close(dec);
            return rc;
        }

        AVChannelLayout out_layout;
        av_channel_layout_default(&out_layout, (int)dec->info.audio_channels);
        rc = swr_alloc_set_opts2(
            &dec->swr_ctx,
            &out_layout,
            AV_SAMPLE_FMT_FLT,
            (int)dec->info.audio_sample_rate,
            &dec->audio_ctx->ch_layout,
            dec->audio_ctx->sample_fmt,
            dec->audio_ctx->sample_rate,
            0,
            NULL
        );
        av_channel_layout_uninit(&out_layout);
        if (rc < 0 || dec->swr_ctx == NULL) {
            aoidos_decoder_close(dec);
            return rc < 0 ? rc : AVERROR(ENOMEM);
        }
        rc = swr_init(dec->swr_ctx);
        if (rc < 0) {
            aoidos_decoder_close(dec);
            return rc;
        }
    }

    /* 音视频并行拉取时各自读取独立容器游标，避免较短轨道 EOF 阻塞另一轨道。 */
    if (role == AOIDOS_DEMUX_ROLE_PLAYBACK && dec->video_ctx != NULL && dec->audio_ctx != NULL) {
        rc = open_format_context(path, &dec->audio_fmt_ctx);
        if (rc < 0) {
            aoidos_decoder_close(dec);
            return rc;
        }
    }

    dec->pkt = av_packet_alloc();
    dec->frame = av_frame_alloc();
    if (dec->pkt == NULL || dec->frame == NULL) {
        aoidos_decoder_close(dec);
        return AVERROR(ENOMEM);
    }

    *out_decoder = dec;
    return 0;
}

AOIDOS_MEDIA_API int32_t aoidos_decoder_get_info(
    const AoidosDecoder *dec,
    AoidosMediaInfo *out_info
) {
    if (dec == NULL || out_info == NULL) {
        return AVERROR(EINVAL);
    }
    *out_info = dec->info;
    return 0;
}

static int32_t convert_frame_to_rgba(AoidosDecoder *dec, AVFrame *src, AoidosVideoFrame *out_frame) {
    if (src->width <= 0 || src->height <= 0) {
        return AVERROR_INVALIDDATA;
    }
    uint32_t w = (uint32_t)src->width;
    uint32_t h = (uint32_t)src->height;
    size_t stride = (size_t)w * 4u;
    size_t total = stride * (size_t)h;

    dec->sws_ctx = sws_getCachedContext(
        dec->sws_ctx,
        src->width,
        src->height,
        (enum AVPixelFormat)src->format,
        src->width,
        src->height,
        AV_PIX_FMT_RGBA,
        SWS_BILINEAR,
        NULL,
        NULL,
        NULL
    );
    if (dec->sws_ctx == NULL) {
        return AVERROR(ENOMEM);
    }

    uint8_t *buf = (uint8_t *)malloc(total);
    if (buf == NULL) {
        return AVERROR(ENOMEM);
    }

    uint8_t *dst_data[4] = {buf, NULL, NULL, NULL};
    int dst_linesize[4] = {(int)stride, 0, 0, 0};
    sws_scale(
        dec->sws_ctx,
        (const uint8_t *const *)src->data,
        src->linesize,
        0,
        src->height,
        dst_data,
        dst_linesize
    );

    AVRational tb = dec->fmt_ctx->streams[dec->video_stream_idx]->time_base;
    int64_t best_pts = src->best_effort_timestamp != AV_NOPTS_VALUE
        ? src->best_effort_timestamp
        : src->pts;

    out_frame->pts_us = rescale_pts_to_us(best_pts, tb, dec->timeline_origin_us);
    out_frame->width = w;
    out_frame->height = h;
    out_frame->stride = (uint32_t)stride;
    out_frame->rgba_data = buf;
    out_frame->rgba_len = total;
    return 1;
}

AOIDOS_MEDIA_API int32_t aoidos_decoder_next_video(
    AoidosDecoder *dec,
    AoidosVideoFrame *out_frame
) {
    if (dec == NULL || out_frame == NULL) {
        return AVERROR(EINVAL);
    }
    memset(out_frame, 0, sizeof(*out_frame));
    if (dec->seek_failed) {
        return AVERROR(EIO);
    }

    if (dec->video_ctx == NULL || dec->video_stream_idx < 0 || dec->video_eof) {
        return 0;
    }

    for (;;) {
        int32_t rc = avcodec_receive_frame(dec->video_ctx, dec->frame);
        if (rc == 0) {
            int32_t conv_rc = convert_frame_to_rgba(dec, dec->frame, out_frame);
            av_frame_unref(dec->frame);
            return conv_rc;
        }
        if (rc == AVERROR_EOF) {
            dec->video_eof = 1;
            return 0;
        }
        if (rc != AVERROR(EAGAIN)) {
            return rc;
        }

        AVFormatContext *fmt_ctx = dec->fmt_ctx;
        if (dec->video_demux_eof) {
            avcodec_send_packet(dec->video_ctx, NULL);
            continue;
        }

        rc = av_read_frame(fmt_ctx, dec->pkt);
        if (rc == AVERROR_EOF) {
            dec->video_demux_eof = 1;
            avcodec_send_packet(dec->video_ctx, NULL);
            continue;
        }
        if (rc < 0) {
            return rc;
        }
        if (dec->pkt->stream_index == dec->video_stream_idx) {
            int32_t send_rc = avcodec_send_packet(dec->video_ctx, dec->pkt);
            av_packet_unref(dec->pkt);
            if (send_rc < 0 && send_rc != AVERROR(EAGAIN)) {
                return send_rc;
            }
        } else {
            av_packet_unref(dec->pkt);
        }
    }
}

AOIDOS_MEDIA_API int32_t aoidos_decoder_next_audio(
    AoidosDecoder *dec,
    AoidosAudioChunk *out_chunk
) {
    if (dec == NULL || out_chunk == NULL) {
        return AVERROR(EINVAL);
    }
    memset(out_chunk, 0, sizeof(*out_chunk));
    if (dec->seek_failed) {
        return AVERROR(EIO);
    }

    if (dec->audio_ctx == NULL || dec->swr_ctx == NULL || dec->audio_stream_idx < 0 || dec->audio_eof) {
        return 0;
    }

    for (;;) {
        int32_t rc = avcodec_receive_frame(dec->audio_ctx, dec->frame);
        if (rc == 0) {
            int max_out_samples = (int)av_rescale_rnd(
                swr_get_delay(dec->swr_ctx, dec->audio_ctx->sample_rate) + dec->frame->nb_samples,
                (int64_t)dec->info.audio_sample_rate,
                dec->audio_ctx->sample_rate,
                AV_ROUND_UP
            );
            if (max_out_samples <= 0) {
                av_frame_unref(dec->frame);
                continue;
            }
            size_t total_floats = (size_t)max_out_samples * (size_t)dec->info.audio_channels;
            float *buf = (float *)malloc(total_floats * sizeof(float));
            if (buf == NULL) {
                av_frame_unref(dec->frame);
                return AVERROR(ENOMEM);
            }
            uint8_t *out_planes[1] = {(uint8_t *)buf};
            int converted = swr_convert(
                dec->swr_ctx,
                out_planes,
                max_out_samples,
                (const uint8_t **)dec->frame->extended_data,
                dec->frame->nb_samples
            );
            AVFormatContext *fmt_ctx = dec->audio_fmt_ctx != NULL
                ? dec->audio_fmt_ctx
                : dec->fmt_ctx;
            AVRational tb = fmt_ctx->streams[dec->audio_stream_idx]->time_base;
            int64_t best_pts = dec->frame->best_effort_timestamp != AV_NOPTS_VALUE
                ? dec->frame->best_effort_timestamp
                : dec->frame->pts;
            av_frame_unref(dec->frame);

            if (converted <= 0) {
                free(buf);
                if (converted < 0) {
                    return converted;
                }
                continue;
            }

            out_chunk->pts_us = rescale_pts_to_us(best_pts, tb, dec->timeline_origin_us);
            out_chunk->sample_rate = dec->info.audio_sample_rate;
            out_chunk->channels = dec->info.audio_channels;
            out_chunk->samples = buf;
            out_chunk->sample_count = (size_t)converted * (size_t)dec->info.audio_channels;
            return 1;
        }
        if (rc == AVERROR_EOF) {
            dec->audio_eof = 1;
            return 0;
        }
        if (rc != AVERROR(EAGAIN)) {
            return rc;
        }

        AVFormatContext *fmt_ctx = dec->audio_fmt_ctx != NULL
            ? dec->audio_fmt_ctx
            : dec->fmt_ctx;
        if (dec->audio_demux_eof) {
            avcodec_send_packet(dec->audio_ctx, NULL);
            continue;
        }

        rc = av_read_frame(fmt_ctx, dec->pkt);
        if (rc == AVERROR_EOF) {
            dec->audio_demux_eof = 1;
            avcodec_send_packet(dec->audio_ctx, NULL);
            continue;
        }
        if (rc < 0) {
            return rc;
        }
        if (dec->pkt->stream_index == dec->audio_stream_idx) {
            int32_t send_rc = avcodec_send_packet(dec->audio_ctx, dec->pkt);
            av_packet_unref(dec->pkt);
            if (send_rc < 0 && send_rc != AVERROR(EAGAIN)) {
                return send_rc;
            }
        } else {
            av_packet_unref(dec->pkt);
        }
    }
}

AOIDOS_MEDIA_API int32_t aoidos_decoder_seek(
    AoidosDecoder *dec,
    int64_t target_us
) {
    if (dec == NULL || dec->fmt_ctx == NULL) {
        return AVERROR(EINVAL);
    }
    int64_t clamped = target_us < 0 ? 0 : target_us;
    int64_t absolute_us = saturating_add_i64(clamped, dec->timeline_origin_us);
    int32_t rc = av_seek_frame(dec->fmt_ctx, -1, absolute_us, AVSEEK_FLAG_BACKWARD);
    if (rc < 0) {
        dec->seek_failed = 1;
        return rc;
    }
    if (dec->audio_fmt_ctx != NULL) {
        rc = av_seek_frame(dec->audio_fmt_ctx, -1, absolute_us, AVSEEK_FLAG_BACKWARD);
        if (rc < 0) {
            /* 双游标无法回滚时禁止跨时间线读取，直到后续双 Seek 成功恢复同步。 */
            dec->seek_failed = 1;
            return rc;
        }
    }
    av_packet_unref(dec->pkt);
    if (dec->video_ctx != NULL) {
        avcodec_flush_buffers(dec->video_ctx);
    }
    if (dec->audio_ctx != NULL) {
        avcodec_flush_buffers(dec->audio_ctx);
    }
    if (dec->swr_ctx != NULL) {
        swr_close(dec->swr_ctx);
        rc = swr_init(dec->swr_ctx);
        if (rc < 0) {
            dec->seek_failed = 1;
            return rc;
        }
    }
    dec->video_eof = 0;
    dec->audio_eof = 0;
    dec->video_demux_eof = 0;
    dec->audio_demux_eof = 0;
    dec->seek_failed = 0;
    return 0;
}

AOIDOS_MEDIA_API void aoidos_video_frame_free(AoidosVideoFrame *frame) {
    if (frame == NULL) {
        return;
    }
    free(frame->rgba_data);
    frame->rgba_data = NULL;
    frame->rgba_len = 0;
}

AOIDOS_MEDIA_API void aoidos_audio_chunk_free(AoidosAudioChunk *chunk) {
    if (chunk == NULL) {
        return;
    }
    free(chunk->samples);
    chunk->samples = NULL;
    chunk->sample_count = 0;
}

AOIDOS_MEDIA_API void aoidos_decoder_close(AoidosDecoder *dec) {
    if (dec == NULL) {
        return;
    }
    if (dec->pkt != NULL) {
        av_packet_free(&dec->pkt);
    }
    if (dec->frame != NULL) {
        av_frame_free(&dec->frame);
    }
    if (dec->sws_ctx != NULL) {
        sws_freeContext(dec->sws_ctx);
    }
    if (dec->swr_ctx != NULL) {
        swr_free(&dec->swr_ctx);
    }
    if (dec->video_ctx != NULL) {
        avcodec_free_context(&dec->video_ctx);
    }
    if (dec->audio_ctx != NULL) {
        avcodec_free_context(&dec->audio_ctx);
    }
    if (dec->fmt_ctx != NULL) {
        avformat_close_input(&dec->fmt_ctx);
    }
    if (dec->audio_fmt_ctx != NULL) {
        avformat_close_input(&dec->audio_fmt_ctx);
    }
    free(dec);
}
