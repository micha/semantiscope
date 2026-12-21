#include "components.hpp"

namespace semantiscope::example {

DynamicStorePort make_dynamic_store(StoreRuntime& runtime, unsigned choice) {
  static StoreProvider first;
  static AlternateStoreProvider second;
  if (choice & 1U) {
    return runtime.bind_dynamic<store::Input, store::Result>(second);
  }
  return runtime.bind_dynamic<store::Input, store::Result>(first);
}

}  // namespace semantiscope::example
