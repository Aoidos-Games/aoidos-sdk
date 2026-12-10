// aoidos-llm-worker：离线字幕翻译（llama.cpp / 轻量 NMT）独立 Sidecar。
// 通过 stdin/stdout 长度前缀二进制帧与主进程通信，stderr 仅输出 JSON Lines 日志。

#include "ipc_framing.hpp"

#include <iostream>
#include <sstream>
#include <string>
#include <string_view>

namespace {

constexpr std::string_view kWorkerName = "aoidos-llm-worker";
constexpr std::string_view kWorkerVersion = "0.1.0";

std::string active_backend_label() {
#ifdef AOIDOS_WITH_LLAMA
  return "ggml-dl(llama.cpp)";
#else
  return "ggml-cpu-fallback(standalone)";
#endif
}

int run_self_test() {
  std::stringstream buf(std::ios::in | std::ios::out | std::ios::binary);
  const auto payload = aoidos::ipc::bytes_from_string("llm-ping");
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

int run_ipc_loop() {
  aoidos::ipc::configure_binary_stdio();
  aoidos::ipc::log_jsonl(kWorkerName, "info", "startup", active_backend_label());

  while (const auto frame = aoidos::ipc::read_frame(std::cin)) {
    switch (frame->type) {
      case aoidos::ipc::FrameType::ControlHello: {
        const std::string ack = std::string("{\"worker\":\"") + std::string(kWorkerName) +
                                "\",\"version\":\"" + std::string(kWorkerVersion) +
                                "\",\"abi_major\":" + std::to_string(aoidos::ipc::kAbiMajor) +
                                ",\"backend\":\"" + active_backend_label() + "\"}";
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::ControlHello,
                                 aoidos::ipc::bytes_from_string(ack));
        break;
      }
      case aoidos::ipc::FrameType::Ping:
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::Pong, frame->payload);
        break;
      case aoidos::ipc::FrameType::TranslateBatch: {
        const std::string reply = "{\"bytes\":" + std::to_string(frame->payload.size()) +
                                  ",\"status\":\"accepted\"}";
        aoidos::ipc::write_frame(std::cout, aoidos::ipc::FrameType::TranslateResult,
                                 aoidos::ipc::bytes_from_string(reply));
        break;
      }
      case aoidos::ipc::FrameType::CancelJob:
        aoidos::ipc::log_jsonl(kWorkerName, "info", "cancel_job", "active translation cancelled");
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

}  // namespace

int main(int argc, char** argv) {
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
      std::cout << "用法: " << kWorkerName << " [--version | --self-test]\n"
                << "无参数启动时进入 stdin/stdout 二进制帧 IPC 托管模式。\n";
      return 0;
    }
  }
  return run_ipc_loop();
}
