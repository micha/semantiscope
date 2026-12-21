#pragma once

#include "../generated/protocol.hpp"
#include "runtime.hpp"

namespace semantiscope::example {
namespace store = generated::Store;
namespace client = generated::Client;

// The int64 subset requires all intermediate arithmetic to stay in range.
// These are application implementations, not schema/validation adapters.
struct StoreProvider {
  store::Result operator()(store::State& state, const store::Input& input) const {
    state.value += input.delta;
    return {state.value};
  }
};

struct AlternateStoreProvider {
  store::Result operator()(store::State& state, const store::Input& input) const {
    const auto next = input.delta + state.value;
    state = store::State{next};
    return {next};
  }
};

template <class StorePort>
struct ClientProvider {
  StorePort* store;

  client::Result operator()(client::State& state,
                            const client::Input& input) const {
    // The result is available synchronously; rejection does not undo this call.
    const auto stored = (*store)(store::Input{input.delta});
    ++state.calls;
    return {stored.value, !input.reject};
  }
};

using StoreRuntime = native::Retained<store::State>;
using ClientRuntime = native::Retained<client::State>;
using DynamicStorePort =
    native::DynamicBinding<store::State, store::Input, store::Result>;

// Defined in a separate translation unit, with no LTO, to keep runtime provider
// choice unknown to the benchmark loop's optimizer.
DynamicStorePort make_dynamic_store(StoreRuntime& runtime, unsigned choice);

}  // namespace semantiscope::example
