#pragma once

// 为 IPC 固定请求结构提供轻量 JSON 读写器。
#include <cctype>
#include <cstdint>
#include <map>
#include <stdexcept>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

namespace aoidos::llm::json {

struct Value {
  using Array = std::vector<Value>;
  using Object = std::map<std::string, Value>;
  std::variant<std::nullptr_t, bool, double, std::string, Array, Object> data = nullptr;

  const Value* get(std::string_view key) const {
    const auto* object = std::get_if<Object>(&data);
    if (object == nullptr) return nullptr;
    const auto it = object->find(std::string(key));
    return it == object->end() ? nullptr : &it->second;
  }
  const std::string* string() const { return std::get_if<std::string>(&data); }
  const Array* array() const { return std::get_if<Array>(&data); }
  const Object* object() const { return std::get_if<Object>(&data); }
};

inline void append_utf8(std::string& out, std::uint32_t cp) {
  if (cp <= 0x7f) out.push_back(static_cast<char>(cp));
  else if (cp <= 0x7ff) {
    out.push_back(static_cast<char>(0xc0 | (cp >> 6)));
    out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
  } else if (cp <= 0xffff) {
    out.push_back(static_cast<char>(0xe0 | (cp >> 12)));
    out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3f)));
    out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
  } else {
    out.push_back(static_cast<char>(0xf0 | (cp >> 18)));
    out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3f)));
    out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3f)));
    out.push_back(static_cast<char>(0x80 | (cp & 0x3f)));
  }
}

class Parser {
 public:
  explicit Parser(std::string_view input) : input_(input) {}
  Value parse() {
    Value result = value();
    whitespace();
    if (pos_ != input_.size()) fail("trailing data");
    return result;
  }

 private:
  [[noreturn]] void fail(const char* why) const { throw std::runtime_error(why); }
  void whitespace() { while (pos_ < input_.size() && std::isspace(static_cast<unsigned char>(input_[pos_]))) ++pos_; }
  bool take(char c) { whitespace(); if (pos_ < input_.size() && input_[pos_] == c) { ++pos_; return true; } return false; }
  void literal(std::string_view word) { if (input_.substr(pos_, word.size()) != word) fail("invalid literal"); pos_ += word.size(); }
  std::uint32_t hex4() {
    if (pos_ + 4 > input_.size()) fail("short unicode escape");
    std::uint32_t cp = 0;
    for (int i = 0; i < 4; ++i) {
      const char c = input_[pos_++];
      cp <<= 4;
      if (c >= '0' && c <= '9') cp |= static_cast<unsigned>(c - '0');
      else if (c >= 'a' && c <= 'f') cp |= static_cast<unsigned>(c - 'a' + 10);
      else if (c >= 'A' && c <= 'F') cp |= static_cast<unsigned>(c - 'A' + 10);
      else fail("invalid unicode escape");
    }
    return cp;
  }
  std::string string() {
    if (!take('"')) fail("expected string");
    std::string out;
    while (pos_ < input_.size()) {
      const unsigned char c = static_cast<unsigned char>(input_[pos_++]);
      if (c == '"') return out;
      if (c < 0x20) fail("control character in string");
      if (c != '\\') { out.push_back(static_cast<char>(c)); continue; }
      if (pos_ == input_.size()) fail("short escape");
      switch (input_[pos_++]) {
        case '"': out.push_back('"'); break; case '\\': out.push_back('\\'); break;
        case '/': out.push_back('/'); break; case 'b': out.push_back('\b'); break;
        case 'f': out.push_back('\f'); break; case 'n': out.push_back('\n'); break;
        case 'r': out.push_back('\r'); break; case 't': out.push_back('\t'); break;
        case 'u': {
          std::uint32_t cp = hex4();
          if (cp >= 0xd800 && cp <= 0xdbff) {
            if (pos_ + 2 > input_.size() || input_[pos_] != '\\' || input_[pos_ + 1] != 'u') fail("invalid surrogate");
            pos_ += 2; const auto low = hex4();
            if (low < 0xdc00 || low > 0xdfff) fail("invalid surrogate");
            cp = 0x10000 + ((cp - 0xd800) << 10) + low - 0xdc00;
          }
          append_utf8(out, cp); break;
        }
        default: fail("invalid escape");
      }
    }
    fail("unterminated string");
  }
  Value value() {
    whitespace(); if (pos_ == input_.size()) fail("missing value");
    if (input_[pos_] == '"') { Value v; v.data = string(); return v; }
    if (take('{')) {
      Value::Object object;
      if (take('}')) { Value v; v.data = std::move(object); return v; }
      do { whitespace(); auto key = string(); if (!take(':')) fail("expected colon"); object.emplace(std::move(key), value()); } while (take(','));
      if (!take('}')) fail("expected object end");
      Value v; v.data = std::move(object); return v;
    }
    if (take('[')) {
      Value::Array array;
      if (take(']')) { Value v; v.data = std::move(array); return v; }
      do { array.push_back(value()); } while (take(','));
      if (!take(']')) fail("expected array end");
      Value v; v.data = std::move(array); return v;
    }
    if (input_[pos_] == 't') { literal("true"); Value v; v.data = true; return v; }
    if (input_[pos_] == 'f') { literal("false"); Value v; v.data = false; return v; }
    if (input_[pos_] == 'n') { literal("null"); return {}; }
    const auto start = pos_;
    while (pos_ < input_.size() && std::string_view("-+0123456789.eE").find(input_[pos_]) != std::string_view::npos) ++pos_;
    if (start == pos_) fail("invalid value");
    Value v; v.data = std::stod(std::string(input_.substr(start, pos_ - start))); return v;
  }
  std::string_view input_;
  size_t pos_ = 0;
};

inline std::string quote(std::string_view text) {
  static constexpr char hex[] = "0123456789abcdef";
  std::string out = "\"";
  for (unsigned char c : text) {
    switch (c) {
      case '"': out += "\\\""; break; case '\\': out += "\\\\"; break;
      case '\b': out += "\\b"; break; case '\f': out += "\\f"; break;
      case '\n': out += "\\n"; break; case '\r': out += "\\r"; break; case '\t': out += "\\t"; break;
      default: if (c < 0x20) { out += "\\u00"; out.push_back(hex[c >> 4]); out.push_back(hex[c & 15]); }
               else out.push_back(static_cast<char>(c));
    }
  }
  out.push_back('"'); return out;
}
inline std::string string_array(const std::vector<std::string>& values) {
  std::string out = "[";
  for (size_t i = 0; i < values.size(); ++i) { if (i) out.push_back(','); out += quote(values[i]); }
  out.push_back(']'); return out;
}

inline std::string stringify(const Value& value) {
  if (std::holds_alternative<std::nullptr_t>(value.data)) return "null";
  if (const auto* b = std::get_if<bool>(&value.data)) return *b ? "true" : "false";
  if (const auto* n = std::get_if<double>(&value.data)) return std::to_string(*n);
  if (const auto* s = std::get_if<std::string>(&value.data)) return quote(*s);
  if (const auto* a = std::get_if<Value::Array>(&value.data)) {
    std::string out = "[";
    for (size_t i = 0; i < a->size(); ++i) { if (i) out.push_back(','); out += stringify((*a)[i]); }
    out.push_back(']'); return out;
  }
  const auto& object = std::get<Value::Object>(value.data);
  std::string out = "{"; bool first = true;
  for (const auto& [key, entry] : object) { if (!first) out.push_back(','); first = false; out += quote(key) + ":" + stringify(entry); }
  out.push_back('}'); return out;
}

}  // namespace aoidos::llm::json
