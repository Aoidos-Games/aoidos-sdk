// aoidos-asr-worker：离线语音端点检测（Silero VAD）与语音识别（whisper.cpp）独立 Sidecar。
// 通过 stdin/stdout 长度前缀二进制帧与主进程通信，stderr 仅输出 JSON Lines 日志。

#include "ipc_framing.hpp"
#include "utf8_paths.hpp"

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <limits>
#include <optional>
#include <sstream>
#include <string>
#include <string_view>
#include <system_error>
#include <thread>
#include <vector>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#elif defined(__APPLE__)
#include <mach-o/dyld.h>
#endif

#ifdef AOIDOS_WITH_WHISPER
#include <ggml-backend.h>
#include <whisper.h>
#endif

namespace {

constexpr std::string_view kWorkerName = "aoidos-asr-worker";
constexpr std::string_view kWorkerVersion = AOIDOS_SDK_VERSION;
constexpr std::size_t kPcmBytesPerSample = sizeof(float);
constexpr int kSampleRate = 16000;
static_assert(sizeof(float) == sizeof(std::uint32_t));

struct Options {
  std::optional<std::string> model_path;
  std::optional<std::string> vad_model_path;
  std::string source_language = "auto";
  bool force_cpu = false;
  bool vad_enabled = true;
};

bool read_vad_mode(Options& options, std::string& error) {
  const char* const value = std::getenv("AOIDOS_ASR_VAD_MODE");
  if (value == nullptr || std::string_view(value) == "on") {
    return true;
  }
  if (std::string_view(value) == "off") {
    options.vad_enabled = false;
    return true;
  }
  error = "AOIDOS_ASR_VAD_MODE must be 'on' or 'off'";
  return false;
}

std::optional<std::filesystem::path> executable_path(std::string_view argv0) {
  std::error_code ec;
#ifdef __linux__
  const auto actual = std::filesystem::read_symlink("/proc/self/exe", ec);
  if (!ec && !actual.empty()) {
    return actual;
  }
#elif defined(_WIN32)
  std::wstring buffer(32768, L'\0');
  const DWORD size = GetModuleFileNameW(nullptr, buffer.data(), static_cast<DWORD>(buffer.size()));
  if (size > 0 && size < static_cast<DWORD>(buffer.size())) {
    buffer.resize(size);
    return std::filesystem::path(buffer);
  }
#elif defined(__APPLE__)
  std::uint32_t size = 1024;
  for (;;) {
    std::string buffer(size, '\0');
    if (_NSGetExecutablePath(buffer.data(), &size) == 0) {
      const auto actual = std::filesystem::canonical(buffer.c_str(), ec);
      if (!ec) {
        return actual;
      }
      break;
    }
    if (size <= buffer.size()) {
      break;
    }
  }
#endif
  const auto input = aoidos::paths::from_utf8(argv0);
  if (input.has_parent_path()) {
    const auto actual = std::filesystem::canonical(input, ec);
    if (!ec) {
      return actual;
    }
  }
  return std::nullopt;
}

void discover_bundled_vad_model(int argc, char** argv, Options& options) {
  if (!options.vad_enabled || options.vad_model_path.has_value() || !options.model_path.has_value()) {
    return;
  }
  const auto executable = executable_path(argc > 0 ? argv[0] : "");
  if (!executable.has_value()) {
    return;
  }
  const auto bin_dir = executable->parent_path();
  const std::vector<std::filesystem::path> candidates = {
      bin_dir / "models" / "ggml-silero-v6.2.0.bin",
      bin_dir.parent_path() / "models" / "ggml-silero-v6.2.0.bin",
  };
  std::error_code ec;
  for (const auto& candidate : candidates) {
    if (std::filesystem::is_regular_file(candidate, ec) && !ec) {
      const auto candidate_utf8 = aoidos::paths::to_utf8(candidate);
      options.vad_model_path = candidate_utf8;
      aoidos::ipc::log_jsonl(kWorkerName, "info", "vad_model", candidate_utf8);
      return;
    }
    ec.clear();
  }
}

std::string active_backend_label() {
#ifdef AOIDOS_WITH_WHISPER
  return "ggml-dl(whisper.cpp)";
#else
  return "ggml-cpu-fallback(standalone)";
#endif
}

std::string json_quote(std::string_view input) {
  std::string out;
  out.reserve(input.size() + 8);
  out.push_back('"');
  for (unsigned char ch : input) {
    switch (ch) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\b': out += "\\b"; break;
      case '\f': out += "\\f"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (ch < 0x20) {
          constexpr char kHex[] = "0123456789abcdef";
          out += "\\u00";
          out.push_back(kHex[ch >> 4]);
          out.push_back(kHex[ch & 0x0f]);
        } else {
          out.push_back(static_cast<char>(ch));
        }
    }
  }
  out.push_back('"');
  return out;
}

int run_self_test() {
  std::stringstream buf(std::ios::in | std::ios::out | std::ios::binary);
  const auto payload = aoidos::ipc::bytes_from_string("asr-ping");
  if (!aoidos::ipc::write_frame(buf, aoidos::ipc::FrameType::Ping, payload)) {
    return 1;
  }
  const auto decoded = aoidos::ipc::read_frame(buf);
  if (!decoded.has_value() || decoded->type != aoidos::ipc::FrameType::Ping || decoded->payload != payload) {
    return 2;
  }
  aoidos::ipc::log_jsonl(kWorkerName, "info", "self_test", "binary frame round-trip ok");
  return 0;
}

std::optional<std::vector<float>> decode_pcm(const std::vector<std::uint8_t>& bytes) {
  if (bytes.size() % kPcmBytesPerSample != 0 ||
      bytes.size() / kPcmBytesPerSample > static_cast<std::size_t>(std::numeric_limits<int>::max())) {
    return std::nullopt;
  }

  std::vector<float> samples(bytes.size() / kPcmBytesPerSample);
  for (std::size_t i = 0; i < samples.size(); ++i) {
    const std::size_t offset = i * kPcmBytesPerSample;
    const std::uint32_t bits = static_cast<std::uint32_t>(bytes[offset]) |
                               (static_cast<std::uint32_t>(bytes[offset + 1]) << 8) |
                               (static_cast<std::uint32_t>(bytes[offset + 2]) << 16) |
                               (static_cast<std::uint32_t>(bytes[offset + 3]) << 24);
    samples[i] = std::bit_cast<float>(bits);
    if (!std::isfinite(samples[i])) {
      return std::nullopt;
    }
  }
  return samples;
}

#ifdef AOIDOS_WITH_WHISPER

void whisper_log_callback(enum ggml_log_level, const char* message, void*) {
  if (message == nullptr) {
    return;
  }
  std::string text(message);
  while (!text.empty() && (text.back() == '\n' || text.back() == '\r')) {
    text.pop_back();
  }
  if (!text.empty()) {
    aoidos::ipc::log_jsonl(kWorkerName, "info", "whisper", text);
  }
}

class Recognizer {
 public:
  Recognizer(const Options& options, const char* argv0) : options_(options), argv0_(argv0) {}

  ~Recognizer() {
    if (context_ != nullptr) {
      whisper_free(context_);
    }
  }

  bool initialize(std::string& error) {
    if (context_ != nullptr) {
      return true;
    }
    if (!options_.model_path.has_value()) {
      error = "no Whisper model configured (start with --model <path>)";
      return false;
    }

    load_backends();
    whisper_log_set(whisper_log_callback, nullptr);
    auto context_params = whisper_context_default_params();
    context_params.use_gpu = !options_.force_cpu;
    context_ = whisper_init_from_file_with_params(options_.model_path->c_str(), context_params);
    if (context_ == nullptr && !options_.force_cpu) {
      aoidos::ipc::log_jsonl(kWorkerName, "warning", "backend_fallback",
                             "GPU-capable initialization failed; retrying on CPU");
      context_params.use_gpu = false;
      context_ = whisper_init_from_file_with_params(options_.model_path->c_str(), context_params);
    }
    if (context_ == nullptr) {
      error = "failed to load Whisper model: " + *options_.model_path;
      return false;
    }
    return true;
  }

  std::optional<std::string> transcribe(const std::vector<float>& samples, std::string& error) {
    if (!initialize(error)) {
      return std::nullopt;
    }
    if (samples.empty()) {
      return std::string("{\"segments\":[]}");
    }

    auto params = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    params.n_threads = static_cast<int>(std::min(8u, std::max(1u, std::thread::hardware_concurrency())));
    params.no_context = true;
    params.print_progress = false;
    params.print_realtime = false;
    params.print_timestamps = false;
    params.print_special = false;
    params.language = options_.source_language == "auto" ? nullptr : options_.source_language.c_str();
    // nullptr 自动识别语言并继续解码，detect_language 则只识别语言。
    params.detect_language = false;
    params.vad = options_.vad_enabled && options_.vad_model_path.has_value();
    if (params.vad) {
      params.vad_model_path = options_.vad_model_path->c_str();
      params.vad_params.max_speech_duration_s = 15.0f;
      params.vad_params.speech_pad_ms = 200;
    }

    if (whisper_full(context_, params, samples.data(), static_cast<int>(samples.size())) != 0) {
      error = "Whisper failed to transcribe the PCM chunk";
      return std::nullopt;
    }

    std::ostringstream json;
    json << "{\"segments\":[";
    const int count = whisper_full_n_segments(context_);
    bool first = true;
    const int64_t chunk_duration_ms = static_cast<int64_t>(samples.size()) * 1000 / kSampleRate;
    for (int i = 0; i < count; ++i) {
      const char* text = whisper_full_get_segment_text(context_, i);
      if (text == nullptr || *text == '\0') {
        continue;
      }
      // Whisper 时间戳以厘秒计，限制在当前 PCM 窗口内。
      int64_t start_ms = whisper_full_get_segment_t0(context_, i) * 10;
      int64_t end_ms = whisper_full_get_segment_t1(context_, i) * 10;
      start_ms = std::clamp<int64_t>(start_ms, 0, chunk_duration_ms);
      end_ms = std::clamp<int64_t>(end_ms, start_ms, chunk_duration_ms);
      if (end_ms <= start_ms) continue;
      if (!first) {
        json << ',';
      }
      first = false;
      json << "{\"start_ms\":" << start_ms << ",\"end_ms\":" << end_ms
           << ",\"text\":" << json_quote(text) << '}';
    }
    json << "]}";
    return json.str();
  }

 private:
  void load_backends() {
    if (backends_loaded_) {
      return;
    }
    backends_loaded_ = true;

    // 动态后端探测可能初始化 GPU 驱动，延迟到首条推理请求，避免阻塞 IPC 握手。
    ggml_log_set(whisper_log_callback, nullptr);
    if (auto path = executable_path(argv0_)) {
      const auto bin_dir = path->parent_path();
      const auto bin_dir_utf8 = aoidos::paths::to_utf8(bin_dir);
      ggml_backend_load_all_from_path(bin_dir_utf8.c_str());
#ifndef _WIN32
      const auto lib_dir_utf8 = aoidos::paths::to_utf8(bin_dir.parent_path() / "lib");
      ggml_backend_load_all_from_path(lib_dir_utf8.c_str());
#endif
    }
  }

  const Options& options_;
  const char* argv0_;
  bool backends_loaded_ = false;
  whisper_context* context_ = nullptr;
};

#endif

int run_ipc_loop(const Options& options, const char* argv0) {
#ifndef AOIDOS_WITH_WHISPER
  (void)options;
  (void)argv0;
#endif
  aoidos::ipc::configure_binary_stdio();
  aoidos::ipc::log_jsonl(kWorkerName, "info", "startup", active_backend_label());

#ifdef AOIDOS_WITH_WHISPER
  Recognizer recognizer(options, argv0);
#endif

  while (const auto frame = aoidos::ipc::read_frame(std::cin)) {
    switch (frame->type) {
      case aoidos::ipc::FrameType::ControlHello: {
#ifdef AOIDOS_WITH_WHISPER
        const bool inference = options.model_path.has_value();
#else
        const bool inference = false;
#endif
        const std::string ack = std::string("{\"worker\":\"") + std::string(kWorkerName) +
                                "\",\"version\":\"" + std::string(kWorkerVersion) +
                                "\",\"abi_major\":" + std::to_string(aoidos::ipc::kAbiMajor) +
                                ",\"backend\":" + json_quote(active_backend_label()) +
                                ",\"inference\":" + (inference ? "true" : "false") +
                                ",\"vad_enabled\":" + (options.vad_enabled ? "true" : "false") + "}";
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::ControlHello,
                                 aoidos::ipc::bytes_from_string(ack));
        break;
      }
      case aoidos::ipc::FrameType::Ping:
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::Pong, frame->payload);
        break;
      case aoidos::ipc::FrameType::AudioPcmChunk: {
        auto samples = decode_pcm(frame->payload);
        if (!samples.has_value()) {
          aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::Error,
                                   aoidos::ipc::bytes_from_string("invalid PCM chunk: expected finite f32 LE mono 16kHz"));
          break;
        }
#ifdef AOIDOS_WITH_WHISPER
        std::string error;
        auto result = recognizer.transcribe(*samples, error);
        if (!result.has_value()) {
          aoidos::ipc::log_jsonl(kWorkerName, "error", "inference", error);
          aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::Error,
                                   aoidos::ipc::bytes_from_string(error));
          break;
        }
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::AsrSegment,
                                 aoidos::ipc::bytes_from_string(*result));
#else
        const std::string error = "aoidos-asr-worker was built without AOIDOS_ENABLE_WHISPER";
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::Error,
                                 aoidos::ipc::bytes_from_string(error));
#endif
        break;
      }
      case aoidos::ipc::FrameType::CancelJob:
        aoidos::ipc::log_jsonl(kWorkerName, "info", "cancel_job", "no active cancellable job");
        break;
      case aoidos::ipc::FrameType::Shutdown:
        aoidos::ipc::log_jsonl(kWorkerName, "info", "shutdown", "clean exit requested");
        return 0;
      default:
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::Error,
                                 aoidos::ipc::bytes_from_string("unsupported frame type"));
        break;
    }
  }
  return 0;
}

bool parse_options(int argc, char** argv, Options& options, std::string& error) {
  for (int i = 1; i < argc; ++i) {
    const std::string_view arg(argv[i]);
    if (arg == "--model" || arg == "--vad-model" || arg == "--source-language") {
      if (i + 1 >= argc) {
        error = std::string(arg) + " requires a value";
        return false;
      }
      const std::string value(argv[++i]);
      if (value.empty()) {
        error = std::string(arg) + " requires a non-empty value";
        return false;
      }
      if (arg == "--model") {
        options.model_path = value;
      } else if (arg == "--vad-model") {
        options.vad_model_path = value;
      } else {
        options.source_language = value;
      }
    } else if (arg == "--cpu") {
      options.force_cpu = true;
    } else {
      error = "unknown argument: " + std::string(arg);
      return false;
    }
  }

#ifdef AOIDOS_WITH_WHISPER
  if (options.source_language != "auto" && whisper_lang_id(options.source_language.c_str()) < 0) {
    error = "unsupported source language code: " + options.source_language;
    return false;
  }
#endif
  if (options.vad_enabled && options.vad_model_path.has_value() && !options.model_path.has_value()) {
    error = "--vad-model requires --model";
    return false;
  }
  return true;
}

}  // namespace

int worker_main(int argc, char** argv) {
  Options options;
  for (int i = 1; i < argc; ++i) {
    const std::string_view arg(argv[i]);
    if (arg == "--version") {
      std::cout << kWorkerName << ' ' << kWorkerVersion << " (abi_major=" << aoidos::ipc::kAbiMajor
                << ", backend=" << active_backend_label() << ")\n";
      return 0;
    }
    if (arg == "--self-test") {
      return run_self_test();
    }
    if (arg == "--help" || arg == "-h") {
      std::cout << "用法: " << kWorkerName
                << " [--model <path>] [--vad-model <path>] [--source-language <code|auto>] [--cpu]\n"
                << "AOIDOS_ASR_VAD_MODE=off 可关闭语音活动检测，默认为 on。\n"
                << "无参数启动时进入 stdin/stdout 二进制帧 IPC 托管模式。\n";
      return 0;
    }
  }

  std::string error;
  if (!read_vad_mode(options, error)) {
    aoidos::ipc::log_jsonl(kWorkerName, "error", "environment", error);
    return 2;
  }
  if (!parse_options(argc, argv, options, error)) {
    aoidos::ipc::log_jsonl(kWorkerName, "error", "arguments", error);
    return 2;
  }
  discover_bundled_vad_model(argc, argv, options);
#ifdef AOIDOS_WITH_WHISPER
  if (options.model_path.has_value() && options.vad_enabled && !options.vad_model_path.has_value()) {
    aoidos::ipc::log_jsonl(kWorkerName, "error", "arguments", "bundled Silero model missing; set --vad-model");
    return 2;
  }
#endif
  return run_ipc_loop(options, argc > 0 ? argv[0] : "");
}

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
  try {
    return aoidos::paths::run_with_utf8_arguments(argc, argv, worker_main);
  } catch (const std::exception& error) {
    aoidos::ipc::log_jsonl(kWorkerName, "error", "arguments", error.what());
    return 2;
  }
}
#else
int main(int argc, char** argv) { return worker_main(argc, argv); }
#endif
