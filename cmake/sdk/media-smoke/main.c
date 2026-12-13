#include <ass/ass.h>
#include <libavcodec/avcodec.h>
#include <libavutil/avutil.h>
#include <aoidos_ffmpeg_bridge.h>

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fail(const char *message, const char *file) {
    fprintf(stderr, "media smoke failed: %s (%s)\n", message, file);
    return 1;
}

static int path_join(char *out, size_t size, const char *directory, const char *name) {
    int n = snprintf(out, size, "%s/%s", directory, name);
    return n < 0 || (size_t)n >= size;
}

static int open_decoder(const char *path, AoidosDecoder **out) {
    *out = NULL;
    return aoidos_decoder_open(path, AOIDOS_DEMUX_ROLE_PLAYBACK, out);
}

static int check_frame(AoidosVideoFrame *frame, int64_t pts, const char *file) {
    size_t i;
    int red = 0;
    if (frame->width != 64 || frame->height != 48 || frame->stride != 256 || frame->rgba_len != 12288 ||
        frame->rgba_data == NULL || frame->pts_us != pts) {
        fprintf(stderr, "unexpected video frame: %ux%u stride=%u pts=%" PRId64 " expected=%" PRId64 "\n",
                frame->width, frame->height, frame->stride, frame->pts_us, pts);
        return fail("frame layout or timestamp", file);
    }
    for (i = 0; i < frame->rgba_len; i += 4) {
        red |= frame->rgba_data[i];
    }
    return red == 0 ? fail("red pixel channel is empty", file) : 0;
}

static int next_video(AoidosDecoder *decoder, int64_t pts, const char *file) {
    AoidosVideoFrame frame = {0};
    int rc = aoidos_decoder_next_video(decoder, &frame);
    int result = 0;
    if (rc != 1) {
        fprintf(stderr, "next_video returned %d at pts=%" PRId64 "\n", rc, pts);
        return fail("video decode", file);
    }
    result = check_frame(&frame, pts, file);
    aoidos_video_frame_free(&frame);
    return result;
}

static int verify_av1(const char *path) {
    AoidosDecoder *decoder = NULL;
    AoidosVideoFrame eof = {0};
    int i;
    int rc = open_decoder(path, &decoder);
    if (rc != 0 || decoder == NULL) {
        fprintf(stderr, "decoder open returned %d\n", rc);
        return fail("open", path);
    }
    for (i = 0; i < 8; ++i) {
        if (next_video(decoder, (int64_t)i * 250000, path)) {
            aoidos_decoder_close(decoder);
            return 1;
        }
    }
    rc = aoidos_decoder_next_video(decoder, &eof);
    if (rc != 0) {
        aoidos_video_frame_free(&eof);
        aoidos_decoder_close(decoder);
        return fail("expected EOF after final frame", path);
    }
    if (aoidos_decoder_seek(decoder, 1000000) != 0) {
        aoidos_decoder_close(decoder);
        return fail("seek to one second", path);
    }
    for (i = 4; i < 8; ++i) {
        if (next_video(decoder, (int64_t)i * 250000, path)) {
            aoidos_decoder_close(decoder);
            return 1;
        }
    }
    rc = aoidos_decoder_next_video(decoder, &eof);
    aoidos_decoder_close(decoder);
    if (rc != 0) {
        aoidos_video_frame_free(&eof);
        return fail("expected EOF after seek tail", path);
    }
    printf("AV1 decode, seek and EOF passed: %s\n", path);
    return 0;
}

static int verify_offset_timeline(const char *path) {
    AoidosDecoder *decoder = NULL;
    AoidosMediaInfo info = {0};
    AoidosAudioChunk audio = {0};
    AoidosVideoFrame video = {0};
    int rc = open_decoder(path, &decoder);
    if (rc != 0 || decoder == NULL) return fail("open offset fixture", path);
    if (aoidos_decoder_get_info(decoder, &info) != 0 || info.duration_us < 3000000 || info.duration_us > 3100000) {
        aoidos_decoder_close(decoder);
        return fail("duration API or demux start normalization", path);
    }
    rc = aoidos_decoder_next_audio(decoder, &audio);
    if (rc != 1 || llabs(audio.pts_us) > 50000) {
        aoidos_audio_chunk_free(&audio);
        aoidos_decoder_close(decoder);
        return fail("audio timeline origin", path);
    }
    aoidos_audio_chunk_free(&audio);
    rc = aoidos_decoder_next_video(decoder, &video);
    if (rc != 1 || video.pts_us < 0 || video.pts_us > 50000) {
        aoidos_video_frame_free(&video);
        aoidos_decoder_close(decoder);
        return fail("video timeline origin", path);
    }
    aoidos_video_frame_free(&video);
    if (aoidos_decoder_seek(decoder, 1000000) != 0) {
        aoidos_decoder_close(decoder);
        return fail("offset timeline seek", path);
    }
    rc = aoidos_decoder_next_video(decoder, &video);
    aoidos_decoder_close(decoder);
    if (rc != 1 || video.pts_us < 900000 || video.pts_us > 1300000) {
        aoidos_video_frame_free(&video);
        return fail("offset timeline seek result", path);
    }
    aoidos_video_frame_free(&video);
    printf("A/V common origin, duration and seek passed: %s\n", path);
    return 0;
}

static int drain_video(AoidosDecoder *decoder, size_t *count, const char *file) {
    *count = 0;
    for (;;) {
        AoidosVideoFrame frame = {0};
        int rc = aoidos_decoder_next_video(decoder, &frame);
        if (rc == 0) return 0;
        if (rc < 0) return fail("video drain", file);
        ++*count;
        aoidos_video_frame_free(&frame);
    }
}

static int drain_audio(AoidosDecoder *decoder, size_t *chunks, size_t *samples, const char *file) {
    *chunks = 0;
    *samples = 0;
    for (;;) {
        AoidosAudioChunk chunk = {0};
        int rc = aoidos_decoder_next_audio(decoder, &chunk);
        if (rc == 0) return 0;
        if (rc < 0 || chunk.channels == 0) {
            aoidos_audio_chunk_free(&chunk);
            return fail("audio drain", file);
        }
        ++*chunks;
        *samples += chunk.sample_count / chunk.channels;
        aoidos_audio_chunk_free(&chunk);
    }
}

static int measure(const char *path, int video_first, size_t *videos, size_t *chunks, size_t *samples) {
    AoidosDecoder *decoder = NULL;
    int rc = open_decoder(path, &decoder);
    if (rc != 0 || decoder == NULL) return fail("open independent cursor fixture", path);
    if (video_first) {
        rc = drain_video(decoder, videos, path) || drain_audio(decoder, chunks, samples, path);
    } else {
        rc = drain_audio(decoder, chunks, samples, path) || drain_video(decoder, videos, path);
    }
    aoidos_decoder_close(decoder);
    return rc;
}

static int measure_single_track(const char *path, int video_only, size_t *count, size_t *samples) {
    AoidosDecoder *decoder = NULL;
    int rc = open_decoder(path, &decoder);
    if (rc != 0 || decoder == NULL) return fail("open single-track fixture", path);
    if (video_only) {
        rc = drain_video(decoder, count, path);
        *samples = 0;
    } else {
        rc = drain_audio(decoder, count, samples, path);
    }
    aoidos_decoder_close(decoder);
    return rc;
}

static int verify_independent_cursors(const char *path) {
    size_t expected_videos, expected_chunks, expected_samples;
    size_t videos, chunks, samples;
    size_t reverse_videos, reverse_chunks, reverse_samples;
    if (measure_single_track(path, 1, &expected_videos, &expected_samples) ||
        measure_single_track(path, 0, &expected_chunks, &expected_samples) ||
        measure(path, 1, &videos, &chunks, &samples) ||
        measure(path, 0, &reverse_videos, &reverse_chunks, &reverse_samples)) return 1;
    if (expected_videos != 800 || expected_chunks != 1501 || videos != expected_videos ||
        chunks != expected_chunks || samples != expected_samples || reverse_videos != expected_videos ||
        reverse_chunks != expected_chunks || reverse_samples != expected_samples) {
        fprintf(stderr, "independent cursor counts: video=%zu audio=%zu/%zu expected=%zu/1501\n",
                expected_videos, expected_chunks, expected_samples, videos);
        return fail("interleaved stream cursors", path);
    }
    printf("independent audio/video cursors passed: %s\n", path);
    return 0;
}

int main(int argc, char **argv) {
    char fixture[4096];
    const char *license = avutil_license();
    const char *configuration = avcodec_configuration();
    if (argc != 2) {
        fputs("usage: aoidos-media-smoke <fixture-dir>\n", stderr);
        return 2;
    }
    if (aoidos_ffmpeg_verify_lgpl() != 0 || license == NULL || strstr(license, "LGPL") == NULL ||
        configuration == NULL || strstr(configuration, "--enable-gpl") != NULL ||
        strstr(configuration, "--enable-nonfree") != NULL || ass_library_version() <= 0) {
        fputs("FFmpeg LGPL, configure, bridge or libass check failed\n", stderr);
        return 1;
    }
    if (path_join(fixture, sizeof(fixture), argv[1], "av1-8bit.mp4") || verify_av1(fixture)) return 1;
    if (path_join(fixture, sizeof(fixture), argv[1], "av1-10bit.mkv") || verify_av1(fixture)) return 1;
    if (path_join(fixture, sizeof(fixture), argv[1], "offset-timeline.ts") || verify_offset_timeline(fixture)) return 1;
    if (path_join(fixture, sizeof(fixture), argv[1], "independent-cursors.ts") || verify_independent_cursors(fixture)) return 1;
    printf("FFmpeg license=%s; libass version=%d\n", license, ass_library_version());
    return 0;
}
