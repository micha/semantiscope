#include <algorithm>
#include <bit>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

#include "components.hpp"

namespace ex = semantiscope::example;
using Input = ex::client::Input;

struct RunResult {
  std::int64_t final_value;
  std::uint64_t checksum;
};

static inline std::uint64_t consume(std::uint64_t hash,
                                    const ex::client::Result& result) {
  return std::rotl(hash, 7) ^ static_cast<std::uint64_t>(result.value) ^
         static_cast<std::uint64_t>(result.accepted);
}

// The baseline is intentionally handwritten/flattened, with no binding runtime.
// The generated value types are identical across every variant.
extern "C" [[gnu::noinline]] RunResult run_direct(const Input* inputs,
                                                   std::size_t count,
                                                   std::size_t rounds,
                                                   unsigned /*choice*/) {
  ex::store::State store_state{0};
  ex::client::State client_state{0};
  ex::client::Result result{0, false};
  std::uint64_t checksum = 0x75902d38b14f6a09ULL;
  for (std::size_t round = 0; round < rounds; ++round) {
    for (std::size_t i = 0; i < count; ++i) {
      store_state.value += inputs[i].delta;
      ++client_state.calls;
      result = {store_state.value, !inputs[i].reject};
      checksum = consume(checksum, result);
    }
  }
  return {result.value, checksum};
}

extern "C" [[gnu::noinline]] RunResult run_static(const Input* inputs,
                                                   std::size_t count,
                                                   std::size_t rounds,
                                                   unsigned /*choice*/) {
  ex::StoreRuntime store_runtime({0});
  ex::ClientRuntime client_runtime({0});
  auto store = store_runtime.bind<ex::store::Input, ex::store::Result>(
      ex::StoreProvider{});
  auto client = client_runtime.bind<Input, ex::client::Result>(
      ex::ClientProvider<decltype(store)>{&store});
  ex::client::Result result{0, false};
  std::uint64_t checksum = 0x75902d38b14f6a09ULL;
  for (std::size_t round = 0; round < rounds; ++round) {
    for (std::size_t i = 0; i < count; ++i) {
      result = client(inputs[i]);
      checksum = consume(checksum, result);
    }
  }
  return {result.value, checksum};
}

extern "C" [[gnu::noinline]] RunResult run_dynamic(const Input* inputs,
                                                    std::size_t count,
                                                    std::size_t rounds,
                                                    unsigned choice) {
  ex::StoreRuntime store_runtime({0});
  ex::ClientRuntime client_runtime({0});
  auto store = ex::make_dynamic_store(store_runtime, choice);
  auto client = client_runtime.bind<Input, ex::client::Result>(
      ex::ClientProvider<decltype(store)>{&store});
  ex::client::Result result{0, false};
  std::uint64_t checksum = 0x75902d38b14f6a09ULL;
  for (std::size_t round = 0; round < rounds; ++round) {
    for (std::size_t i = 0; i < count; ++i) {
      result = client(inputs[i]);
      checksum = consume(checksum, result);
    }
  }
  return {result.value, checksum};
}

int main(int argc, char** argv) {
  try {
    if (argc != 5) {
      throw std::runtime_error("usage: benchmark direct|static|dynamic rounds seed choice");
    }
    const std::string variant = argv[1];
    const auto rounds = std::stoull(argv[2]);
    auto seed = std::stoull(argv[3]);
    const auto choice = static_cast<unsigned>(std::stoul(argv[4]));
    if (rounds == 0 || rounds > 1000000 || seed == 0) {
      throw std::runtime_error("rounds must be 1..1000000; seed must be nonzero");
    }
    auto run = variant == "direct" ? run_direct
               : variant == "static" ? run_static
               : variant == "dynamic" ? run_dynamic
                                      : nullptr;
    if (run == nullptr) throw std::runtime_error("unknown variant");
    constexpr std::size_t count = 4096;
    std::vector<Input> inputs;
    inputs.reserve(count);
    for (std::size_t i = 0; i < count; ++i) {
      seed ^= seed << 13;
      seed ^= seed >> 7;
      seed ^= seed << 17;
      inputs.push_back({static_cast<std::int64_t>(seed & 1023U) - 512,
                        (seed & 1024U) != 0});
    }
    // Bounded inputs and <=4.096e9 calls keep all signed intermediates in range.
    const auto warmup = run(inputs.data(), inputs.size(), 64, choice);
    volatile std::uint64_t warmup_sink = warmup.checksum;
    (void)warmup_sink;
    asm volatile("" ::: "memory");
    const auto start = std::chrono::steady_clock::now();
    const auto result = run(inputs.data(), inputs.size(), rounds, choice);
    asm volatile("" ::: "memory");
    const auto end = std::chrono::steady_clock::now();
    const auto elapsed =
        std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();
    std::cout << "{\"variant\":\"" << variant << "\",\"rounds\":" << rounds
              << ",\"operations\":" << rounds * count
              << ",\"elapsed_ns\":" << elapsed
              << ",\"final_value\":" << result.final_value
              << ",\"checksum\":" << result.checksum << "}\n";
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return EXIT_FAILURE;
  }
}
