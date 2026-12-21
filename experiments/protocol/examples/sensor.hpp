#pragma once
#include "../generated/protocol.hpp"

// Normal second-domain implementation, not a validator adapter or custom sink.
namespace semantiscope::example {
struct SensorProvider {
  generated::Sensor::Result operator()(generated::Sensor::State& state,
                                       const generated::Sensor::Input& input) const {
    state.current.enabled = input.enable;
    return {state.current.enabled};
  }
};
}
