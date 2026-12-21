#!/usr/bin/env python3
"""Falsifiable checks of generic generation using real Quint, not mock IR types."""
import importlib.util
import json
import os
import pathlib
import shlex
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROBES = ROOT / 'generated' / 'probes'
PROBES.mkdir(exist_ok=True)
spec = importlib.util.spec_from_file_location('generator', ROOT / 'scripts' / 'generate.py')
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)


def typed(name, source):
    path = PROBES / (name + '.qnt')
    out = PROBES / (name + '.json')
    path.write_text(source)
    subprocess.run(['quint', 'typecheck', str(path), '--out', str(out)], cwd=ROOT, check=True)
    return json.loads(out.read_text())


def rejected(ir, expected):
    try:
        generator.generate(ir)
    except ValueError as error:
        assert expected in str(error), str(error)
        return str(error)
    raise AssertionError('unsupported or invalid IR unexpectedly accepted')


base = json.loads((ROOT / 'generated' / 'quint-ir.json').read_text())
assert generator.generate(base) == (ROOT / 'generated' / 'protocol.hpp').read_text()
# Changing a real declaration changes the generated interface/descriptor without
# adding any generator branch, field map, or observer adapter.
mutation = typed('field_added', '''module NewDomain {
  type State = { health: int, label: str }
  type Input = { reset: bool }
  type Result = { ok: bool }
}
''')
changed = generator.generate(mutation)
assert 'std::int64_t health;' in changed
assert 'std::string label;' in changed
assert 'f("health", value.health);' in changed
(PROBES / 'field_added.hpp').write_text(changed)
empty = typed('empty_record', '''module Empty {
  type State = {}
}
''')
(PROBES / 'empty_record.hpp').write_text(generator.generate(empty))
empty_cpp = PROBES / 'empty_record.cpp'
empty_cpp.write_text('''#include "empty_record.hpp"
int main() {
  semantiscope::generated::Empty::State state;
  semantiscope::generated::reflect(state, [](const char*, const auto&) {});
}
''')
subprocess.run(shlex.split(os.environ.get('CXX', 'c++')) + [
    '-std=c++20', '-Wall', '-Wextra', '-Werror', '-pedantic',
    str(empty_cpp), '-o', str(PROBES / 'empty_record')], cwd=ROOT, check=True)
subprocess.run([str(PROBES / 'empty_record')], cwd=ROOT, check=True)
unsupported = typed('unsupported', '''module Unsupported {
  type State = { values: Set[int] }
  type Input = { delta: int }
  type Result = { ok: bool }
}
''')
set_error = rejected(unsupported, "unsupported Quint boundary type 'set'")
collision = typed('sum_name_collision', '''module Collision {
  type A_B = X(int)
  type A = B_X(int)
}
''')
assert 'variant-name collision' in rejected(collision, 'variant-name collision')
reserved = typed('reserved_module', '''module Descriptor {
  type State = { value: int }
}
''')
assert 'reserved generated module name' in rejected(reserved, 'reserved generated module name')
parse_only = dict(base, stage='parsing')
assert 'successful real Quint typecheck' in rejected(parse_only, 'successful real Quint typecheck')
no_types = dict(base)
del no_types['types']
assert 'missing inferred type table' in rejected(no_types, 'missing inferred type table')
invalid = dict(base, errors=[{'explanation': 'deliberate negative fixture'}])
assert 'successful real Quint typecheck' in rejected(invalid, 'successful real Quint typecheck')
print('generation_checks=PASS real_quint_added_field=PASS deterministic=PASS empty_record_compile=PASS')
print('fail_closed_set=' + set_error)
print('fail_closed_parse_only=PASS fail_closed_missing_types=PASS fail_closed_type_errors=PASS')
print('fail_closed_cross_sum_generated_name_collision=PASS fail_closed_reserved_module_name=PASS')
