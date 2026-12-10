#pragma once

// aoidos-sdk 双独立 AI Sidecar 共享二进制帧 IPC 协议与 stderr JSONL 日志工具。
// 帧格式：[u32_le payload_len][u8 frame_type][payload]
// stdout 专用于二进制帧；所有诊断与进度日志严格输出至 stderr（JSON Lines）。

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

namespace aoidos::ipc {

inline constexpr std::uint32_t kAbiMajor = 1;
inline constexpr std::uint32_t kMaxPayloadBytes = 16u * 1024u * 1024u;

enum class FrameType : std::uint8_t {
  ControlHello = 0x01,
  Ping = 0x02,
  Pong = 0x03,
  CancelJob = 0x04,
  Shutdown = 0x05,
  AudioPcmChunk = 0x10,
  AsrSegment = 0x11,
  TranslateBatch = 0x20,
  TranslateResult = 0x21,
  Error = 0xFF,
};

struct Frame {
  FrameType type = FrameType::Error;
  std::vector<std::uint8_t> payload;
};

inline void configure_binary_stdio() {
#ifdef _WIN32
  _setmode(_fileno(stdin), _O_BINARY);
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
}

inline std::string escape_json(std::string_view input) {
  std::string out;
  out.reserve(input.size() + 8);
  for (char ch : input) {
    switch (ch) {
      case '"':
        out += "\\\"";
        break;
      case '\\':
        out += "\\\\";
        break;
      case '\n':
        out += "\\n";
        break;
      case '\r':
        out += "\\r";
        break;
      case '\t':
        out += "\\t";
        break;
      default:
        out.push_back(ch);
        break;
    }
  }
  return out;
}

inline void log_jsonl(std::string_view worker, std::string_view level, std::string_view event,
                      std::string_view message) {
  std::cerr << "{\"worker\":\"" << escape_json(worker) << "\",\"level\":\"" << escape_json(level)
            << "\",\"event\":\"" << escape_json(event) << "\",\"message\":\"" << escape_json(message)
            << "\"}\n";
  std::cerr.flush();
}

inline std::optional<Frame> read_frame(std::istream& in) {
  std::uint8_t header[5]{};
  if (!in.read(reinterpret_cast<char*>(header), sizeof(header))) {
    return std::nullopt;
  }

  const std::uint32_t payload_len =
      static_cast<std::uint32_t>(header[0]) | (static_cast<std::uint32_t>(header[1]) << 8) |
      (static_cast<std::uint32_t>(header[2]) << 16) | (static_cast<std::uint32_t>(header[3]) << 24);
  if (payload_len > kMaxPayloadBytes) {
    return std::nullopt;
  }

  Frame frame;
  frame.type = static_cast<FrameType>(header[4]);
  frame.payload.resize(payload_len);
  if (payload_len > 0 &&
      !in.read(reinterpret_cast<char*>(frame.payload.data()), static_cast<std::streamsize>(payload_len))) {
    return std::nullopt;
  }
  return frame;
}

inline bool write_frame(std::ostream& out, FrameType type, const std::vector<std::uint8_t>& payload) {
  if (payload.size() > kMaxPayloadBytes) {
    return false;
  }
  const auto len = static_cast<std::uint32_t>(payload.size());
  const std::uint8_t header[5] = {
      static_cast<std::uint8_t>(len & 0xFFu),
      static_cast<std::uint8_t>((len >> 8) & 0xFFu),
      static_cast<std::uint8_t>((len >> 16) & 0xFFu),
      static_cast<std::uint8_t>((len >> 24) & 0xFFu),
      static_cast<std::uint8_t>(type),
  };
  out.write(reinterpret_cast<const char*>(header), sizeof(header));
  if (!payload.empty()) {
    out.write(reinterpret_cast<const char*>(payload.data()), static_cast<std::streamsize>(payload.size()));
  }
  out.flush();
  return static_cast<bool>(out);
}

inline std::vector<std::uint8_t> bytes_from_string(std::string_view text) {
  return std::vector<std::uint8_t>(text.begin(), text.end());
}

}  // namespace aoidos::ipc
