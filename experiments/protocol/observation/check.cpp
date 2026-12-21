#define SEMANTISCOPE_OBSERVE
#include "observe.hpp"
#include "../native/runtime.hpp"
#include "../examples/sensor.hpp"
#include <cassert>
#include <cstdlib>
#include <iostream>
#include <new>
#include <string>

namespace {
bool count_allocations = false;
std::size_t allocations = 0;
}
void* operator new(std::size_t size) {
  if (count_allocations) ++allocations;
  if (void* p = std::malloc(size ? size : 1)) return p;
  throw std::bad_alloc();
}
void operator delete(void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }
void* operator new[](std::size_t size) { return ::operator new(size); }
void operator delete[](void* p) noexcept { ::operator delete(p); }
void operator delete[](void* p, std::size_t) noexcept { ::operator delete(p); }

int main() {
  namespace g = semantiscope::generated;
  namespace o = semantiscope::observation;
  g::Store::State store{17};
  g::Client::State client{2};
  g::Sensor::State sensor{{"probe\n\"", true}, {1, 2, 3}};
  g::Protocol::Step call = g::Protocol::Step_Call{{4}};
  g::Protocol::Step returned = g::Protocol::Step_Return{{21}};

  // Unit fixtures are application values, NOT handwritten adapters or verdicts.
  assert(o::snapshot_json(store) == "{\"value\":17}");
  assert(o::snapshot_json(client) == "{\"calls\":2}");
  assert(o::snapshot_json(sensor) == "{\"current\":{\"label\":\"probe\\u000a\\\"\",\"enabled\":true},\"samples\":[1,2,3]}");
  assert(o::snapshot_json(call) == "{\"Call\":{\"delta\":4}}");
  assert(o::snapshot_json(returned) == "{\"Return\":{\"value\":21}}");
  const auto before = o::snapshot_json(sensor);
  sensor.samples[1] = 99;
  assert(o::snapshot_json(sensor) != before);

  std::size_t leaves = 0;
  const void* seen_address = nullptr;
  count_allocations = true;
  o::for_each_leaf(store, [&](const auto& leaf) { seen_address = &leaf; ++leaves; });
  o::for_each_leaf(client, [&](const auto&) { ++leaves; });
  o::for_each_leaf(sensor, [&](const auto&) { ++leaves; });
  o::for_each_leaf(call, [&](const auto&) { ++leaves; });
  o::for_each_leaf(returned, [&](const auto&) { ++leaves; });
  count_allocations = false;
  assert(allocations == 0);
  assert(seen_address == &store.value);
  assert(leaves == 9);

  // The unrelated component uses the exact same generic binding/observer. These
  // expected fixture values do not establish Quint/native behavioral agreement.
  semantiscope::native::Retained<g::Sensor::State> sensor_runtime(sensor);
  auto sensor_port = sensor_runtime.bind<g::Sensor::Input, g::Sensor::Result>(
    semantiscope::example::SensorProvider{});
  const auto sensor_result = sensor_port({false});
  assert(!sensor_result.enabled);
  assert(o::snapshot_json(sensor_runtime.observe()) ==
    "{\"current\":{\"label\":\"probe\\u000a\\\"\",\"enabled\":false},\"samples\":[1,99,3]}");

  std::cout << "generic_observation=PASS leaves=" << leaves
            << " traversal_allocations=" << allocations
            << " borrowed_store_leaf=" << (seen_address == &store.value) << '\n';
  o::write_json(std::cout, sensor_runtime.observe());
  std::cout << '\n';
  o::write_json(std::cout, call);
  std::cout << '\n';
  o::write_json(std::cout, returned);
  std::cout << '\n';
}
