// aoidos-llm-worker：基于 llama.cpp 的离线字幕翻译独立 Sidecar。
// stdout 仅承载长度前缀二进制帧；stderr 仅承载 JSON Lines 日志。

#include "ipc_framing.hpp"
#include "json.hpp"
#include "utf8_paths.hpp"

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <limits>
#include <memory>
#include <optional>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#ifdef AOIDOS_WITH_LLAMA
#include <llama.h>
#include <ggml-backend.h>
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#elif defined(__APPLE__)
#include <mach-o/dyld.h>
#else
#include <unistd.h>
#endif
#endif

namespace {

constexpr std::string_view kWorkerName = "aoidos-llm-worker";
constexpr std::string_view kWorkerVersion = AOIDOS_SDK_VERSION;
constexpr size_t kMaxLines = 64;
constexpr size_t kMaxOutputTokens = 2048;
constexpr size_t kMaxPromptBytes = 256 * 1024;
using aoidos::llm::json::Value;

struct Options {
  std::string model_path;
  int gpu_layers = 0;
};

struct Request {
  std::string source_language = "auto";
  std::string target_language = "zh";
  std::vector<std::string> lines;
  std::vector<std::string> context;
  Value::Object glossary;
};

std::string active_backend_label(const Options& options) {
#ifdef AOIDOS_WITH_LLAMA
  if (!options.model_path.empty()) return options.gpu_layers == 0 ? "ggml-cpu(llama.cpp)" : "ggml-dl(llama.cpp)";
  return "ggml-cpu(llama.cpp; model-unconfigured)";
#else
  (void)options;
  return "standalone(no-llama-runtime)";
#endif
}

void log_event(std::string_view level, std::string_view event, std::string_view message) {
  aoidos::ipc::log_jsonl(kWorkerName, level, event, message);
}

std::string frame_string(const aoidos::ipc::Frame& frame) {
  return std::string(frame.payload.begin(), frame.payload.end());
}

bool parse_string_list(const Value* value, std::vector<std::string>& target, bool required, std::string& error) {
  if (value == nullptr) {
    if (required) error = "missing string array";
    return !required;
  }
  const auto* array = value->array();
  if (array == nullptr) { error = "expected string array"; return false; }
  if (array->size() > kMaxLines) { error = "too many lines (limit 64)"; return false; }
  for (const auto& entry : *array) {
    const auto* text = entry.string();
    if (text == nullptr) { error = "array entries must be strings"; return false; }
    target.push_back(*text);
  }
  return true;
}

std::optional<Request> parse_request(std::string_view payload, std::string& error) {
  try {
    const Value root = aoidos::llm::json::Parser(payload).parse();
    if (root.object() == nullptr) { error = "request must be a JSON object"; return std::nullopt; }
    Request request;
    if (const auto* field = root.get("source_language")) {
      if (field->string() == nullptr) { error = "source_language must be a string"; return std::nullopt; }
      request.source_language = *field->string();
    }
    if (const auto* field = root.get("target_language")) {
      if (field->string() == nullptr) { error = "target_language must be a string"; return std::nullopt; }
      request.target_language = *field->string();
    }
    if (!parse_string_list(root.get("lines"), request.lines, true, error) ||
        !parse_string_list(root.get("context"), request.context, false, error)) return std::nullopt;
    if (const auto* field = root.get("glossary")) {
      if (field->object() == nullptr) { error = "glossary must be a JSON object"; return std::nullopt; }
      request.glossary = *field->object();
    }
    return request;
  } catch (const std::exception& e) {
    error = std::string("invalid JSON request: ") + e.what();
    return std::nullopt;
  }
}

constexpr std::string_view kSubtitleDelimiter = "|||";

[[maybe_unused]] std::string language_name(std::string_view code) {
  if (code == "zh" || code == "zh-Hans" || code == "zh-CN") return "Simplified Chinese";
  if (code == "zh-Hant" || code == "zh-TW") return "Traditional Chinese";
  if (code == "en") return "English";
  if (code == "ja") return "Japanese";
  if (code == "ko") return "Korean";
  if (code == "de") return "German";
  if (code == "es") return "Spanish";
  if (code == "fr") return "French";
  return std::string(code);
}

[[maybe_unused]] std::string make_prompt(const Request& request) {
  std::ostringstream prompt;
  if (!request.context.empty()) {
    prompt << "Background subtitles (context only):\n";
    for (const auto& line : request.context) prompt << line << '\n';
  }
  if (!request.glossary.empty()) {
    Value glossary; glossary.data = request.glossary;
    prompt << "Use these terminology translations: " << aoidos::llm::json::stringify(glossary) << "\n";
  }
  if (request.lines.size() > 1) {
    prompt << "Retain the separator " << kSubtitleDelimiter << " between subtitle segments.\n";
  }
  prompt << "Translate the text below";
  if (request.source_language != "auto") prompt << " from " << language_name(request.source_language);
  prompt << " into " << language_name(request.target_language) << ". Output only the translation.\n\n";
  for (size_t i = 0; i < request.lines.size(); ++i) {
    if (i != 0) prompt << '\n' << kSubtitleDelimiter << '\n';
    prompt << request.lines[i];
  }
  return prompt.str();
}

[[maybe_unused]] std::vector<std::string> split_translation(std::string_view output, bool batched) {
  std::vector<std::string> lines;
  for (;;) {
    const auto separator = batched ? output.find(kSubtitleDelimiter) : std::string_view::npos;
    auto line = output.substr(0, separator);
    const auto first = line.find_first_not_of(" \t\r\n");
    if (first == std::string_view::npos) return {};
    const auto last = line.find_last_not_of(" \t\r\n");
    lines.emplace_back(line.substr(first, last - first + 1));
    if (separator == std::string_view::npos) return lines;
    output.remove_prefix(separator + kSubtitleDelimiter.size());
  }
}

#ifdef AOIDOS_WITH_LLAMA

std::filesystem::path executable_directory(const char* argv0) {
#ifdef _WIN32
  std::wstring executable_file(32768, L'\0');
  const DWORD count = GetModuleFileNameW(nullptr, executable_file.data(), static_cast<DWORD>(executable_file.size()));
  if (count > 0 && count < executable_file.size()) { executable_file.resize(count); return std::filesystem::path(executable_file).parent_path(); }
#elif defined(__APPLE__)
  uint32_t size = 0;
  _NSGetExecutablePath(nullptr, &size);
  std::string executable_file(size, '\0');
  if (_NSGetExecutablePath(executable_file.data(), &size) == 0) return std::filesystem::weakly_canonical(executable_file.c_str()).parent_path();
#else
  std::string executable_file(4096, '\0');
  const auto count = readlink("/proc/self/exe", executable_file.data(), executable_file.size());
  if (count > 0) { executable_file.resize(static_cast<size_t>(count)); return std::filesystem::path(executable_file).parent_path(); }
#endif
  std::error_code ec;
  const auto fallback_path = std::filesystem::absolute(aoidos::paths::from_utf8(argv0), ec);
  return ec ? std::filesystem::current_path() : fallback_path.parent_path();
}

void load_dynamic_backends(const char* argv0) {
  const auto executable_dir = executable_directory(argv0);
  std::vector<std::filesystem::path> plugin_dirs{executable_dir};
#ifndef _WIN32
  plugin_dirs.push_back(executable_dir / ".." / "lib");
#endif
  const auto override_dir =
#ifdef _WIN32
      aoidos::paths::environment_utf8(L"AOIDOS_GGML_PLUGIN_DIR");
#else
      [] {
        const char* value = std::getenv("AOIDOS_GGML_PLUGIN_DIR");
        return value == nullptr ? std::string{} : std::string(value);
      }();
#endif
  if (!override_dir.empty()) {
    const auto override_path = aoidos::paths::from_utf8(override_dir);
    if (std::filesystem::is_directory(override_path)) plugin_dirs.push_back(override_path);
    else log_event("warning", "backend_path_missing", "AOIDOS_GGML_PLUGIN_DIR does not name a directory");
  }
  std::error_code ec;
  std::vector<std::string> loaded_dirs;
  for (const auto& plugin_dir : plugin_dirs) {
    if (!std::filesystem::is_directory(plugin_dir, ec)) continue;
    const auto path = aoidos::paths::to_utf8(std::filesystem::weakly_canonical(plugin_dir, ec));
    if (path.empty() || std::find(loaded_dirs.begin(), loaded_dirs.end(), path) != loaded_dirs.end()) continue;
    loaded_dirs.push_back(path);
    ggml_backend_load_all_from_path(path.c_str());
  }
}

struct LlamaRuntime {
  explicit LlamaRuntime(const Options& options, const char* argv0)
      : model_path(options.model_path), gpu_layers(options.gpu_layers), argv0(argv0) {}
  ~LlamaRuntime() {
    if (context != nullptr) llama_free(context);
    if (model != nullptr) llama_model_free(model);
    if (initialized) llama_backend_free();
  }
  bool ensure_loaded(std::string& error) {
    if (model != nullptr && context != nullptr) return true;
    if (model_path.empty()) { error = "no model configured; start with --model <path>"; return false; }
    if (!initialized) {
      // 屏蔽上游非 JSONL 诊断，保持 stderr 日志格式符合宿主约定。
      llama_log_set([](ggml_log_level, const char*, void*) {}, nullptr);
      ggml_log_set([](ggml_log_level, const char*, void*) {}, nullptr);
      load_dynamic_backends(argv0);
      llama_backend_init();
      initialized = true;
    }
    auto load = [this](int layers) {
      auto model_params = llama_model_default_params();
      model_params.n_gpu_layers = layers;
      model = llama_model_load_from_file(model_path.c_str(), model_params);
      if (model == nullptr) return false;
      auto context_params = llama_context_default_params();
      context_params.n_ctx = 4096;
      context_params.n_batch = 512;
      context_params.n_ubatch = 512;
      context_params.n_seq_max = 1;
      context_params.n_threads = 8;
      context_params.n_threads_batch = 8;
      context = llama_init_from_model(model, context_params);
      if (context != nullptr) return true;
      llama_model_free(model);
      model = nullptr;
      return false;
    };
    if (!load(gpu_layers)) {
      if (gpu_layers == 0) {
        error = "llama.cpp could not load the configured model on CPU: " + model_path;
        return false;
      }
      log_event("warning", "backend_fallback", "GPU model initialization failed; retrying on CPU");
      if (!load(0)) {
        error = "llama.cpp could not load the configured model on CPU: " + model_path;
        return false;
      }
    }
    vocab = llama_model_get_vocab(model);
    if (vocab == nullptr) {
      llama_free(context);
      llama_model_free(model);
      context = nullptr;
      model = nullptr;
      error = "llama.cpp model has no vocabulary";
      return false;
    }
    log_event("info", "model_loaded", "llama.cpp model and context initialized");
    return true;
  }
  std::string model_path;
  int gpu_layers = 0;
  llama_model* model = nullptr;
  llama_context* context = nullptr;
  const llama_vocab* vocab = nullptr;
  bool initialized = false;
  const char* argv0;
};

std::string make_model_prompt(LlamaRuntime& runtime, const Request& request) {
  const std::string user_content = make_prompt(request);
  char architecture[64] = {};
  llama_model_meta_val_str(runtime.model, "general.architecture", architecture, sizeof(architecture));
  if (std::string_view(architecture) == "hunyuan-dense") {
    // Hy-MT2 的模板没有默认 system prompt；保留模型定义的会话标记。
    return "<｜hy_begin▁of▁sentence｜><｜hy_User｜>" + user_content + "<｜hy_Assistant｜>";
  }
  std::string template_text(16 * 1024, '\0');
  const int32_t template_size = llama_model_meta_val_str(runtime.model, "tokenizer.chat_template",
                                                          template_text.data(), template_text.size());
  if (template_size > 0 && static_cast<size_t>(template_size) < template_text.size()) {
    template_text.resize(static_cast<size_t>(template_size));
    const llama_chat_message messages[] = {{"user", user_content.c_str()}};
    std::vector<char> formatted(std::max<size_t>(8192, user_content.size() * 4 + 1024));
    const int32_t size = llama_chat_apply_template(template_text.c_str(), messages, 1, true,
                                                    formatted.data(), static_cast<int32_t>(formatted.size()));
    if (size > 0 && static_cast<size_t>(size) <= formatted.size()) return std::string(formatted.data(), size);
  }
  // 旧版或自定义 GGUF 未带可用聊天模板时，回退到通用指令格式。
  return "### Instruction:\n" + user_content + "\n### Response:\n";
}

bool infer(LlamaRuntime& runtime, const Request& request, std::vector<std::string>& output, std::string& error) {
  if (!runtime.ensure_loaded(error)) return false;
  if (request.lines.empty()) { output.clear(); return true; }
  const std::string prompt = make_model_prompt(runtime, request);
  if (prompt.size() > kMaxPromptBytes) { error = "translation prompt exceeds 256 KiB limit"; return false; }
  std::vector<llama_token> tokens(std::max<size_t>(4096, prompt.size()));
  int32_t token_count = llama_tokenize(runtime.vocab, prompt.data(), static_cast<int32_t>(prompt.size()),
                                       tokens.data(), static_cast<int32_t>(tokens.size()), !prompt.starts_with("<｜hy_begin"), true);
  if (token_count < 0) { error = "llama.cpp prompt tokenization failed or exceeded token capacity"; return false; }
  tokens.resize(static_cast<size_t>(token_count));
  const size_t context_limit = llama_n_ctx(runtime.context);
  if (tokens.empty() || tokens.size() + 1 >= context_limit) {
    error = "translation prompt exceeds the configured 4096-token context"; return false;
  }
  llama_memory_clear(llama_get_memory(runtime.context), true);
  constexpr size_t chunk = 512;
  for (size_t offset = 0; offset < tokens.size(); offset += chunk) {
    const size_t count = std::min(chunk, tokens.size() - offset);
    llama_batch batch = llama_batch_get_one(tokens.data() + offset, static_cast<int32_t>(count));
    if (llama_decode(runtime.context, batch) != 0) { error = "llama.cpp prompt decode failed"; return false; }
  }
  auto sampler_params = llama_sampler_chain_default_params();
  llama_sampler* sampler = llama_sampler_chain_init(sampler_params);
  if (sampler == nullptr) { error = "llama.cpp sampler initialization failed"; return false; }
  llama_sampler_chain_add(sampler, llama_sampler_init_top_k(20));
  llama_sampler_chain_add(sampler, llama_sampler_init_top_p(0.6f, 1));
  llama_sampler_chain_add(sampler, llama_sampler_init_temp(0.7f));
  llama_sampler_chain_add(sampler, llama_sampler_init_dist(0));
  std::string generated;
  const size_t output_limit = std::min({kMaxOutputTokens, std::max<size_t>(64, request.lines.size() * 80),
                                        context_limit - tokens.size() - 1});
  for (size_t i = 0; i < output_limit; ++i) {
    const llama_token token = llama_sampler_sample(sampler, runtime.context, -1);
    if (llama_vocab_is_eog(runtime.vocab, token)) break;
    char piece[256];
    const int32_t piece_size = llama_token_to_piece(runtime.vocab, token, piece, sizeof(piece), 0, false);
    if (piece_size < 0) { error = "llama.cpp generated token piece exceeds buffer"; llama_sampler_free(sampler); return false; }
    generated.append(piece, static_cast<size_t>(piece_size));
    if (generated.size() > 64 * 1024) { error = "llama.cpp output exceeds 64 KiB limit"; llama_sampler_free(sampler); return false; }
    llama_token next_token = token;
    llama_batch next = llama_batch_get_one(&next_token, 1);
    if (llama_decode(runtime.context, next) != 0) { error = "llama.cpp generation decode failed"; llama_sampler_free(sampler); return false; }
  }
  llama_sampler_free(sampler);
  output = split_translation(generated, request.lines.size() > 1);
  return true;
}

#endif

bool parse_integer(std::string_view text, int& value) {
  const auto result = std::from_chars(text.data(), text.data() + text.size(), value);
  return result.ec == std::errc{} && result.ptr == text.data() + text.size();
}

bool parse_options(int argc, char** argv, Options& options, bool& self_test, std::string& error) {
  for (int i = 1; i < argc; ++i) {
    const std::string_view arg(argv[i]);
    if (arg == "--version") {
      std::cout << kWorkerName << ' ' << kWorkerVersion << " (abi_major=" << aoidos::ipc::kAbiMajor
                << ", backend=" << active_backend_label(options) << ")\n";
      std::exit(0);
    }
    if (arg == "--self-test") { self_test = true; continue; }
    if (arg == "--help" || arg == "-h") {
      std::cout << "用法: " << kWorkerName << " [--model <path>] [--gpu-layers <integer>] [--version | --self-test]\n"
                << "无参数启动时进入 stdin/stdout 二进制帧 IPC 托管模式。\n";
      std::exit(0);
    }
    if ((arg == "--model" || arg == "--gpu-layers") && i + 1 >= argc) { error = std::string(arg) + " 缺少参数"; return false; }
    if (arg == "--model") options.model_path = argv[++i];
    else if (arg == "--gpu-layers") {
      if (!parse_integer(argv[++i], options.gpu_layers) || options.gpu_layers < -1) { error = "--gpu-layers 必须是大于等于 -1 的整数"; return false; }
    } else { error = "未知参数: " + std::string(arg); return false; }
  }
#ifndef AOIDOS_WITH_LLAMA
  if (!options.model_path.empty()) {
    error = "this binary was built without llama.cpp; rebuild with AOIDOS_ENABLE_LLAMA=ON";
    return false;
  }
#endif
  return true;
}

int run_self_test() {
  std::stringstream buf(std::ios::in | std::ios::out | std::ios::binary);
  const auto payload = aoidos::ipc::bytes_from_string("llm-ping");
  if (!aoidos::ipc::write_frame(buf, aoidos::ipc::FrameType::Ping, payload)) return 1;
  const auto decoded = aoidos::ipc::read_frame(buf);
  if (!decoded || decoded->type != aoidos::ipc::FrameType::Ping || decoded->payload != payload) return 2;
  log_event("info", "self_test", "binary frame round-trip ok");
  return 0;
}

bool send_error(std::string_view message) {
  const std::string payload = "{\"error\":" + aoidos::llm::json::quote(message) + "}";
  log_event("error", "request_failed", message);
  return aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::Error, aoidos::ipc::bytes_from_string(payload));
}

int run_ipc_loop(const Options& options, const char* argv0) {
  aoidos::ipc::configure_binary_stdio();
  log_event("info", "startup", active_backend_label(options));
#ifdef AOIDOS_WITH_LLAMA
  std::unique_ptr<LlamaRuntime> runtime = std::make_unique<LlamaRuntime>(options, argv0);
#else
  (void)argv0;
#endif
  while (const auto frame = aoidos::ipc::read_frame(std::cin)) {
    switch (frame->type) {
      case aoidos::ipc::FrameType::ControlHello: {
        const bool configured =
#ifdef AOIDOS_WITH_LLAMA
            !options.model_path.empty();
#else
            false;
#endif
        const std::string ack = std::string("{\"worker\":\"") + std::string(kWorkerName) +
            "\",\"version\":\"" + std::string(kWorkerVersion) + "\",\"abi_major\":" +
            std::to_string(aoidos::ipc::kAbiMajor) + ",\"backend\":" +
            aoidos::llm::json::quote(active_backend_label(options)) + ",\"inference\":" +
            (configured ? "true" : "false") + "}";
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::ControlHello, aoidos::ipc::bytes_from_string(ack));
        break;
      }
      case aoidos::ipc::FrameType::Ping:
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::Pong, frame->payload);
        break;
      case aoidos::ipc::FrameType::TranslateBatch: {
        std::string error;
        const auto request = parse_request(frame_string(*frame), error);
        if (!request) { send_error(error); break; }
        std::vector<std::string> translations;
#ifdef AOIDOS_WITH_LLAMA
        if (!infer(*runtime, *request, translations, error)) { send_error(error); break; }
#else
        (void)translations;
        send_error("llama.cpp inference is unavailable in this build");
        break;
#endif
        const std::string reply = "{\"status\":\"accepted\",\"lines\":" +
            aoidos::llm::json::string_array(translations) + "}";
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::TranslateResult, aoidos::ipc::bytes_from_string(reply));
        break;
      }
      case aoidos::ipc::FrameType::CancelJob:
        log_event("info", "cancel_job", "active translation cancellation requested");
        break;
      case aoidos::ipc::FrameType::Shutdown:
        log_event("info", "shutdown", "clean exit requested");
        return 0;
      default:
        send_error("unsupported frame type");
        break;
    }
  }
  return 0;
}

}  // namespace

int worker_main(int argc, char** argv) {
  Options options;
  bool self_test = false;
  std::string error;
  if (!parse_options(argc, argv, options, self_test, error)) {
    log_event("error", "startup_failed", error);
    return 2;
  }
  if (self_test) return run_self_test();
  return run_ipc_loop(options, argv[0]);
}

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
  try {
    return aoidos::paths::run_with_utf8_arguments(argc, argv, worker_main);
  } catch (const std::exception& error) {
    log_event("error", "arguments", error.what());
    return 2;
  }
}
#else
int main(int argc, char** argv) { return worker_main(argc, argv); }
#endif
