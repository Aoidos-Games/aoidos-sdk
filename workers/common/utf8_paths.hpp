// 第一方 Worker 与原生 SDK 之间统一使用 UTF-8 表示路径。
#pragma once

#include <filesystem>
#include <string>
#include <string_view>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <cstdlib>
#include <stdexcept>
#include <vector>
#endif

namespace aoidos::paths {

inline std::filesystem::path from_utf8(std::string_view value) {
#ifdef _WIN32
#if __cplusplus >= 202002L
  std::u8string encoded;
  encoded.reserve(value.size());
  for (const unsigned char byte : value) encoded.push_back(static_cast<char8_t>(byte));
  return std::filesystem::path(encoded);
#else
  return std::filesystem::u8path(value.begin(), value.end());
#endif
#else
  return std::filesystem::path(std::string(value));
#endif
}

inline std::string to_utf8(const std::filesystem::path& value) {
#ifdef _WIN32
  const auto encoded = value.u8string();
  return std::string(encoded.begin(), encoded.end());
#else
  return value.string();
#endif
}

#ifdef _WIN32
inline std::string from_wide(std::wstring_view value) {
  if (value.empty()) return {};
  const int required = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value.data(),
                                            static_cast<int>(value.size()), nullptr, 0, nullptr, nullptr);
  if (required <= 0) throw std::runtime_error("Windows argument is not valid UTF-16");
  std::string result(static_cast<std::size_t>(required), '\0');
  if (WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value.data(), static_cast<int>(value.size()),
                          result.data(), required, nullptr, nullptr) != required) {
    throw std::runtime_error("failed to encode Windows argument as UTF-8");
  }
  return result;
}

inline std::string environment_utf8(const wchar_t* name) {
  const wchar_t* value = _wgetenv(name);
  return value == nullptr ? std::string{} : from_wide(value);
}

template <typename Entry>
int run_with_utf8_arguments(int argc, wchar_t** wide_argv, Entry entry) {
  std::vector<std::string> arguments;
  arguments.reserve(static_cast<std::size_t>(argc));
  for (int i = 0; i < argc; ++i) arguments.push_back(from_wide(wide_argv[i]));
  std::vector<char*> argv;
  argv.reserve(arguments.size());
  for (auto& argument : arguments) argv.push_back(argument.data());
  return entry(argc, argv.data());
}
#endif

}  // namespace aoidos::paths
