#pragma once
#include "../generated/protocol.hpp"
#include <cstddef>
#include <ostream>
#include <sstream>
#include <type_traits>

// Validation infrastructure: no component names, switch tables, or handwritten
// field mappings. Production does not call this code or materialize snapshots.
namespace semantiscope::observation {
template<class T> struct is_vector : std::false_type {};
template<class T, class A> struct is_vector<std::vector<T, A>> : std::true_type {};
template<class T> struct is_variant : std::false_type {};
template<class... T> struct is_variant<std::variant<T...>> : std::true_type {};
template<class T> struct is_tuple : std::false_type {};
template<class... T> struct is_tuple<std::tuple<T...>> : std::true_type {};
template<class T> concept Record = requires { generated::Descriptor<T>::name; };

// Traverses actual state without allocating, cloning the state, registering
// application-specific callbacks, or serializing. Leaves are borrowed except
// packed vector<bool>, whose proxy materializes a scalar bool. Sink chooses work.
template<class T, class F>
void for_each_leaf(const T& value, F&& sink) {
  if constexpr (Record<T>) {
    generated::reflect(value, [&](const char*, const auto& member) {
      for_each_leaf(member, sink);
    });
  } else if constexpr (is_vector<T>::value) {
    // vector<bool> uses proxies, so iterate using its actual reference type.
    for (const auto& member : value) for_each_leaf(member, sink);
  } else if constexpr (is_variant<T>::value) {
    std::visit([&](const auto& member) { for_each_leaf(member, sink); }, value);
  } else if constexpr (is_tuple<T>::value) {
    std::apply([&](const auto&... member) { (for_each_leaf(member, sink), ...); }, value);
  } else {
    sink(value);
  }
}

inline void quoted(std::ostream& out, const std::string& text) {
  constexpr char hex[] = "0123456789abcdef";
  out.put('"');
  for (unsigned char ch : text) {
    if (ch == '"' || ch == '\\') { out.put('\\'); out.put(static_cast<char>(ch)); }
    else if (ch < 0x20) { out << "\\u00"; out.put(hex[ch >> 4]); out.put(hex[ch & 15]); }
    else out.put(static_cast<char>(ch));
  }
  out.put('"');
}

template<class T>
void write_json(std::ostream& out, const T& value) {
  if constexpr (Record<T>) {
    out.put('{');
    bool first = true;
    generated::reflect(value, [&](const char* name, const auto& member) {
      if (!first) out.put(',');
      first = false;
      // Field names are restricted generated identifiers, requiring no escaping.
      out << '"' << name << "\":";
      write_json(out, member);
    });
    out.put('}');
  } else if constexpr (is_vector<T>::value) {
    out.put('[');
    bool first = true;
    for (const auto& member : value) {
      if (!first) out.put(',');
      first = false;
      write_json(out, member);
    }
    out.put(']');
  } else if constexpr (is_variant<T>::value) {
    std::visit([&](const auto& member) { write_json(out, member); }, value);
  } else if constexpr (is_tuple<T>::value) {
    out.put('[');
    bool first = true;
    std::apply([&](const auto&... member) {
      ((first ? (void)(first = false) : (void)out.put(','), write_json(out, member)), ...);
    }, value);
    out.put(']');
  } else if constexpr (std::is_same_v<T, std::string>) {
    quoted(out, value);
  } else if constexpr (std::is_same_v<T, bool>) {
    out << (value ? "true" : "false");
  } else {
    static_assert(std::is_integral_v<T>, "unsupported generated leaf");
    out << value;
  }
}

template<class T> std::string snapshot_json(const T& value) {
  std::ostringstream out;
  write_json(out, value);
  return out.str();
}
} // namespace semantiscope::observation
