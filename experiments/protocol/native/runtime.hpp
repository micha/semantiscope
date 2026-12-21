#pragma once

#include <concepts>
#include <type_traits>
#include <utility>

namespace semantiscope::native {

template <class State, class Input, class Result, class Implementation>
class StaticBinding {
  static_assert(std::same_as<
      std::invoke_result_t<Implementation&, State&, const Input&>, Result>,
      "provider result must exactly match the generated contract result");

 public:
  StaticBinding(State& state, Implementation implementation)
      : state_(&state), implementation_(std::move(implementation)) {}

  Result operator()(const Input& input) {
    return implementation_(*state_, input);
  }

 private:
  State* state_;
  [[no_unique_address]] Implementation implementation_;
};

// Implementation objects must outlive the binding. The state is not replaced
// when an implementation is rebound. This form deliberately retains dispatch.
template <class State, class Input, class Result>
class DynamicBinding {
 public:
  template <class Implementation>
  DynamicBinding(State& state, Implementation& implementation) : state_(&state) {
    rebind(implementation);
  }

  template <class Implementation>
  void rebind(Implementation& implementation) {
    static_assert(std::same_as<
        std::invoke_result_t<Implementation&, State&, const Input&>, Result>,
        "provider result must exactly match the generated contract result");
    implementation_ = &implementation;
    call_ = [](void* implementation, State& state, const Input& input) -> Result {
      return (*static_cast<Implementation*>(implementation))(state, input);
    };
  }

  Result operator()(const Input& input) {
    return call_(implementation_, *state_, input);
  }

 private:
  State* state_;
  void* implementation_;
  Result (*call_)(void*, State&, const Input&);
};

// Retained logical state is owned independently of an implementation or binding.
// The owner must outlive its bindings; non-movability keeps bound addresses stable.
// Native encapsulation is an engineering convention, not a sandbox/security ABI.
template <class State>
class Retained {
 public:
  explicit Retained(State initial) : state_(std::move(initial)) {}
  Retained(const Retained&) = delete;
  Retained& operator=(const Retained&) = delete;

  template <class Input, class Result, class Implementation>
  auto bind(Implementation implementation) {
    return StaticBinding<State, Input, Result, Implementation>(
        state_, std::move(implementation));
  }

  template <class Input, class Result, class Implementation>
  auto bind_dynamic(Implementation& implementation) {
    return DynamicBinding<State, Input, Result>(state_, implementation);
  }

#ifdef SEMANTISCOPE_OBSERVE
  const State& observe() const { return state_; }
#endif

 private:
  State state_;
};

}  // namespace semantiscope::native
