// Generic wire/descriptor selftests, not application conformance verdicts.
#include "json.hpp"
#include <cassert>
#include <functional>
static void rejects(const std::function<void()>& f) {
  bool threw=false;try{f();}catch(const std::exception&){threw=true;}assert(threw);
}
int main() {
  for(const auto& source: {"null", "true", "false", "0", "-0", "9007199254740991", "-9007199254740991",
      "[]", "{}", "[false,1,\"x\"]", "{\"nested\":{\"a\":[1,2,3]}}"}) {
    const auto parsed=wire::parse(source);
    assert(wire::dump(wire::parse(wire::dump(parsed)))==wire::dump(parsed));
  }
  const auto text=wire::parse("\"quote\\\"slash\\\\newline\\nnull\\u0000emoji\\ud83d\\ude00\"");
  assert(text.string().find('\0')!=std::string::npos);
  assert(text.string().find("😀")!=std::string::npos);
  assert(wire::parse(wire::dump(text)).string()==text.string());
  for(const auto& source: {"", "01", "-01", "1.0", "1e0", "-", "true false", "9007199254740992", "-9007199254740992",
      "{\"a\":1,\"a\":2}", "[1,]", "{\"a\":1,}", "\"\\ud800\"", "\"\\udfff\"", "\"\\ud800\\u0000\"", "\"\\x41\""})
    rejects([&]{(void)wire::parse(source);});
  namespace g=semantiscope::generated;
  // Both mutation and const observation are driven by generated descriptors.
  g::store::State value{};
  std::size_t visited=0;
  g::reflect(value,[&](const char*,auto&){++visited;});
  assert(visited==3);
  const auto initial=wire::parse("{\"published\":[{\"key\":\"α😀\\n\",\"value\":3}],\"staged\":[],\"active\":false}");
  const auto state=wire::decode<g::store::State>(initial);
  assert(wire::dump(wire::encode(state))==wire::dump(initial));
  rejects([]{(void)wire::decode<g::store::State>(wire::parse("{\"published\":[],\"staged\":[],\"active\":false,\"extra\":0}"));});
  rejects([]{(void)wire::decode<g::store::State>(wire::parse("{\"published\":[],\"active\":false}"));});
  rejects([]{(void)wire::decode<g::store::State>(wire::parse("{\"published\":[],\"staged\":[],\"active\":0}"));});
  std::cout<<"PASS generic JSON framing, Unicode, safe-integer subset, strict records, generated mutable/const descriptors\n";
}
