#include <cstdlib>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <type_traits>

#include "components.hpp"
#include "../observation/observe.hpp"

namespace ex = semantiscope::example;
namespace rt = semantiscope::native;

static unsigned checks = 0;
static void require(bool condition, const char* message) {
  ++checks;
  if (!condition) throw std::runtime_error(message);
}

template <class T>
std::string json(const T& value) {
  std::ostringstream out;
  semantiscope::observation::write_json(out, value);
  return out.str();
}

template <class ClientPort>
void check_nested_history(ClientPort& client, ex::StoreRuntime& store_runtime,
                          ex::ClientRuntime& client_runtime) {
  const auto accepted = client({7, false});
  require(accepted.value == 17 && accepted.accepted,
          "synchronous provider result must reach client");
  const auto rejected = client({5, true});
  require(rejected.value == 22 && !rejected.accepted,
          "outer rejection must return provider result");
  // Stop the history at rejection: no later operation exposes a hidden defect.
  require(store_runtime.observe().value == 22,
          "provider state must survive caller rejection");
  require(client_runtime.observe().calls == 2,
          "caller retained state must include rejected request");
  std::cout << "{\"history\":\"reject_after_nested_call\",\"store\":"
            << json(store_runtime.observe()) << ",\"client\":"
            << json(client_runtime.observe()) << ",\"result\":"
            << json(rejected) << "}\n";
}

int main() {
  try {
    {
      ex::StoreRuntime store_runtime({10});
      ex::ClientRuntime client_runtime({0});
      auto store = store_runtime.bind<ex::store::Input, ex::store::Result>(
          ex::StoreProvider{});
      auto client = client_runtime.bind<ex::client::Input, ex::client::Result>(
          ex::ClientProvider<decltype(store)>{&store});
      check_nested_history(client, store_runtime, client_runtime);
      auto replacement = store_runtime.bind<ex::store::Input, ex::store::Result>(
          ex::AlternateStoreProvider{});
      auto replacement_client =
          client_runtime.bind<ex::client::Input, ex::client::Result>(
              ex::ClientProvider<decltype(replacement)>{&replacement});
      const auto result = replacement_client({3, false});
      require(result.value == 25 && result.accepted,
              "static implementation replacement must retain logical state");
      require(store_runtime.observe().value == 25 &&
                  client_runtime.observe().calls == 3,
              "replacement must act on the same runtime-owned states");
      std::cout << "{\"history\":\"static_reconstruction\",\"store\":"
                << json(store_runtime.observe()) << ",\"client\":"
                << json(client_runtime.observe()) << ",\"result\":"
                << json(result) << "}\n";
    }
    {
      ex::StoreRuntime store_runtime({10});
      ex::ClientRuntime client_runtime({0});
      ex::StoreProvider first;
      ex::AlternateStoreProvider second;
      auto store = store_runtime.bind_dynamic<ex::store::Input, ex::store::Result>(
          first);
      auto client = client_runtime.bind<ex::client::Input, ex::client::Result>(
          ex::ClientProvider<decltype(store)>{&store});
      check_nested_history(client, store_runtime, client_runtime);
      // This exact caller binding is used both before and after rebinding.
      store.rebind(second);
      const auto result = client({3, false});
      require(result.value == 25 && result.accepted,
              "runtime rebind must preserve store identity and nested results");
      require(client_runtime.observe().calls == 3 &&
                  store_runtime.observe().value == 25,
              "rebind must preserve both retained states");
      std::cout << "{\"history\":\"runtime_rebind\",\"store\":"
                << json(store_runtime.observe()) << ",\"client\":"
                << json(client_runtime.observe()) << ",\"result\":"
                << json(result) << "}\n";
    }
    // Serializer edge cases are independent of either application's fields.
    require(json(std::string("quote\"\n\t\\")) ==
                "\"quote\\\"\\u000a\\u0009\\\\\"",
            "generic observation must escape strings");
    require(json(true) == "true" && json(std::int64_t{-19}) == "-19",
            "generic observation primitives must be JSON");
    std::cout << "{\"native_checks\":\"passed\",\"checks\":" << checks
              << "}\n";
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return EXIT_FAILURE;
  }
}
