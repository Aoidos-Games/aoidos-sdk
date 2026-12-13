#include "utf8_paths.hpp"

#include <cstdint>
#include <exception>
#include <fstream>
#include <iostream>
#include <iterator>
#include <string>
#include <vector>

namespace {

constexpr std::uint8_t kHello = 0x01;
constexpr std::uint8_t kPing = 0x02;
constexpr std::uint8_t kPong = 0x03;
constexpr std::uint8_t kAudio = 0x10;
constexpr std::uint8_t kTranslate = 0x20;
constexpr std::uint8_t kShutdown = 0x05;
constexpr std::uint8_t kError = 0xff;

void append_frame(std::vector<std::uint8_t>& out, std::uint8_t type, const std::string& payload) {
  const auto size = static_cast<std::uint32_t>(payload.size());
  out.push_back(static_cast<std::uint8_t>(size));
  out.push_back(static_cast<std::uint8_t>(size >> 8));
  out.push_back(static_cast<std::uint8_t>(size >> 16));
  out.push_back(static_cast<std::uint8_t>(size >> 24));
  out.push_back(type);
  out.insert(out.end(), payload.begin(), payload.end());
}

bool check_frames(const std::vector<std::uint8_t>& data, bool configured, const std::string& version) {
  std::vector<std::pair<std::uint8_t, std::string>> frames;
  std::size_t at = 0;
  while (at < data.size()) {
    if (data.size() - at < 5) return false;
    const auto size = static_cast<std::uint32_t>(data[at]) |
                      (static_cast<std::uint32_t>(data[at + 1]) << 8) |
                      (static_cast<std::uint32_t>(data[at + 2]) << 16) |
                      (static_cast<std::uint32_t>(data[at + 3]) << 24);
    const auto type = data[at + 4];
    at += 5;
    if (data.size() - at < size) return false;
    frames.emplace_back(type, std::string(data.begin() + static_cast<std::ptrdiff_t>(at),
                                          data.begin() + static_cast<std::ptrdiff_t>(at + size)));
    at += size;
  }
  if (frames.size() != 3 || frames[0].first != kHello || frames[1].first != kPong ||
      frames[1].second != "heartbeat" || frames[2].first != kError) return false;
  const auto& hello = frames[0].second;
  const std::string expected = configured ? "\"inference\":true" : "\"inference\":false";
  if (hello.find(expected) == std::string::npos || frames[2].second.empty() ||
      hello.find("\"version\":\"" + version + "\"") == std::string::npos ||
      hello.find("\"abi_major\":1") == std::string::npos) return false;
  if (frames[0].second.find("vad_enabled") != std::string::npos) {
    const bool expected_vad = !configured;
    const std::string vad = expected_vad ? "\"vad_enabled\":true" : "\"vad_enabled\":false";
    return hello.find(vad) != std::string::npos;
  }
  return true;
}

bool check_handshake(const std::vector<std::uint8_t>& data, const std::string& version) {
  std::vector<std::uint8_t> copy = data;
  if (copy.size() < 5) return false;
  const auto size = static_cast<std::uint32_t>(copy[0]) |
                    (static_cast<std::uint32_t>(copy[1]) << 8) |
                    (static_cast<std::uint32_t>(copy[2]) << 16) |
                    (static_cast<std::uint32_t>(copy[3]) << 24);
  const std::string hello(copy.begin() + 5, copy.end());
  return copy[4] == kHello && size == copy.size() - 5 &&
         hello.find("\"inference\":true") != std::string::npos &&
         hello.find("\"vad_enabled\":false") != std::string::npos &&
         hello.find("\"version\":\"" + version + "\"") != std::string::npos &&
         hello.find("\"abi_major\":1") != std::string::npos;
}

bool check_unicode_error(const std::vector<std::uint8_t>& data, const std::string& version,
                         const std::string& model_path) {
  if (!check_frames(data, true, version)) return false;
  std::size_t at = 0;
  while (at < data.size()) {
    const auto size = static_cast<std::uint32_t>(data[at]) |
                      (static_cast<std::uint32_t>(data[at + 1]) << 8) |
                      (static_cast<std::uint32_t>(data[at + 2]) << 16) |
                      (static_cast<std::uint32_t>(data[at + 3]) << 24);
    const auto type = data[at + 4];
    at += 5;
    if (type == kError) {
      const std::string error(data.begin() + static_cast<std::ptrdiff_t>(at),
                              data.begin() + static_cast<std::ptrdiff_t>(at + size));
      return error.find(model_path) != std::string::npos;
    }
    at += size;
  }
  return false;
}

}  // 命名空间

int smoke_main(int argc, char** argv) {
  if (argc < 3) return 2;
  const std::string mode = argv[1];
  const auto path = aoidos::paths::from_utf8(argv[2]);
  if (mode == "make") {
    if (argc < 4) return 2;
    const bool asr = std::string(argv[3]) == "asr";
    std::vector<std::uint8_t> bytes;
    append_frame(bytes, kHello, "");
    if (argc == 5 && std::string(argv[4]) == "handshake") {
      append_frame(bytes, kShutdown, "");
      std::ofstream out(path, std::ios::binary);
      out.write(reinterpret_cast<const char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
      return out ? 0 : 1;
    }
    append_frame(bytes, kPing, "heartbeat");
    append_frame(bytes, asr ? kAudio : kTranslate,
                 asr ? std::string("\0\0\0\0", 4) : std::string("{\"lines\":[\"hello\"]}"));
    append_frame(bytes, kShutdown, "");
    std::ofstream out(path, std::ios::binary);
    out.write(reinterpret_cast<const char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
    return out ? 0 : 1;
  }
  if (mode == "check") {
    if (argc < 5 || argc > 6) return 2;
    std::ifstream in(path, std::ios::binary);
    const std::vector<std::uint8_t> bytes{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
    if (std::string(argv[3]) == "handshake") return in && check_handshake(bytes, argv[4]) ? 0 : 1;
    if (std::string(argv[3]) == "unicode")
      return argc == 6 && in && check_unicode_error(bytes, argv[4], argv[5]) ? 0 : 1;
    return in && check_frames(bytes, std::string(argv[3]) == "configured-off", argv[4]) ? 0 : 1;
  }
  return 2;
}

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
  try {
    return aoidos::paths::run_with_utf8_arguments(argc, argv, smoke_main);
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 2;
  }
}
#else
int main(int argc, char** argv) { return smoke_main(argc, argv); }
#endif
