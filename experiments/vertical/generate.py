#!/usr/bin/env python3
"""Disposable Quint 0.34.0 typed-IR -> C++20 interface experiment.

All schema information comes from typechecked Quint JSON. The only application
convention is canonical State/Input/Result names; there are no per-module maps.
This deliberately fails closed outside its small supported type subset.
"""
import argparse
import hashlib
import json
import pathlib
import re
import sys

KEYWORDS = set('alignas alignof and and_eq asm atomic_cancel atomic_commit atomic_noexcept auto bitand bitor bool break case catch char char8_t char16_t char32_t class compl concept const consteval constexpr constinit const_cast continue co_await co_return co_yield decltype default delete do double dynamic_cast else enum explicit export extern false float for friend goto if inline int long mutable namespace new noexcept not not_eq nullptr operator or or_eq private protected public reflexpr register reinterpret_cast requires return short signed sizeof static static_assert static_cast struct switch synchronized template this thread_local throw true try typedef typeid typename union unsigned using virtual void volatile wchar_t while xor xor_eq'.split())


def ident(name):
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', name) or name in KEYWORDS or name == 'std' or '__' in name:
        raise ValueError(f'unsupported C++ identifier: {name!r}')
    return name


def fields(t):
    row = t['fields']
    if row['kind'] == 'empty':
        return []
    if row['kind'] != 'row' or row['other']['kind'] != 'empty':
        raise ValueError('open/extended rows are unsupported')
    return row['fields']


def generate(ir):
    if ir.get('stage') != 'typechecking' or ir.get('errors'):
        raise ValueError('expected successful real Quint typecheck JSON, not parse-only/error output')
    if 'types' not in ir:
        raise ValueError('missing inferred type table')
    definitions = {}
    modules = {}
    for module in ir['modules']:
        m = ident(module['name'])
        if m in {'Descriptor', 'schema_id', 'reflect'}:
            raise ValueError(f'reserved generated module name: {m}')
        modules[m] = {}
        for d in module['declarations']:
            if d['kind'] == 'typedef':
                n = ident(d['name'])
                if d.get('params'):
                    raise ValueError('generic declarations unsupported')
                definitions[(m, n)] = d['type']
                modules[m][n] = d['type']
    if not definitions:
        raise ValueError('no declarations')
    reserved_names = set(definitions)
    emitted, active, lines, descriptors = set(), set(), [], []

    def cpp(t, module):
        kind = t['kind']
        if kind in ('bool', 'int', 'str'):
            return {'bool': 'bool', 'int': 'std::int64_t', 'str': 'std::string'}[kind]
        if kind == 'const':
            parts = t['name'].split('::')
            key = (module, ident(parts[0])) if len(parts) == 1 else tuple(map(ident, parts))
            if len(key) != 2 or key not in definitions:
                raise ValueError(f'unresolved named type {t["name"]!r}')
            emit(key)
            return '::semantiscope::generated::' + '::'.join(key)
        if kind == 'list':
            return 'std::vector<' + cpp(t['elem'], module) + '>'
        if kind == 'tup':
            return 'std::tuple<' + ', '.join(cpp(f['fieldType'], module) for f in fields(t)) + '>'
        raise ValueError(f'unsupported Quint boundary type {kind!r}; no silent approximation')

    def descriptor(module, name, fs, display=None):
        qualified = f'{module}::{name}'
        text = [f'template<> struct Descriptor<{qualified}> {{',
                f'  static constexpr std::string_view name = "{module}.{display or name}";',
                '  template<class V, class F> static constexpr void visit(V& value, F&& f) {']
        text += [f'    f("{label}", value.{member});' for label, member in fs]
        if not fs:
            text += ['    (void)value;', '    (void)f;']
        text += ['  }', '};']
        descriptors.extend(text)

    def emit(key):
        if key in emitted:
            return
        if key in active:
            raise ValueError(f'recursive type unsupported: {key}')
        active.add(key)
        module, name = key
        t = definitions[key]
        kind = t['kind']
        block = [f'namespace {module} {{']
        if kind == 'rec':
            fs = [(ident(f['fieldName']), cpp(f['fieldType'], module)) for f in fields(t)]
            block += [f'struct {name} {{']
            block += [f'  {ty} {field};' for field, ty in fs]
            block += [f'  bool operator==(const {name}&) const = default;', '};']
            descriptor(module, name, [(n, n) for n, _ in fs])
        elif kind == 'sum':
            variants = [(ident(f['fieldName']), cpp(f['fieldType'], module)) for f in fields(t)]
            names = []
            for tag, ty in variants:
                variant_name = name + '_' + tag
                if (module, variant_name) in reserved_names:
                    raise ValueError(f'generated variant-name collision: {variant_name}')
                reserved_names.add((module, variant_name))
                names.append(variant_name)
                block += [f'struct {variant_name} {{', f'  {ty} payload;',
                          f'  bool operator==(const {variant_name}&) const = default;', '};']
                descriptor(module, variant_name, [(tag, 'payload')], name + '.' + tag)
            block += [f'using {name} = std::variant<{", ".join(names)}>;']
        else:
            block += [f'using {name} = {cpp(t, module)};']
        block += ['}', '']
        lines.extend(block)
        active.remove(key)
        emitted.add(key)

    for key in sorted(definitions):
        emit(key)
    for module, types in sorted(modules.items()):
        if {'State', 'Input', 'Result'} <= set(types):
            if 'Contract' in types:
                raise ValueError(f'reserved generated name {module}::Contract')
            lines += [f'namespace {module} {{', 'struct Contract {',
                      '  using state_type = State;', '  using input_type = Input;',
                      '  using result_type = Result;',
                      f'  static constexpr std::string_view name = "{module}";', '};', '}']
    schema = [{'module': m, 'name': n, 'type': t} for (m, n), t in sorted(definitions.items())]
    # IDs are parser metadata, not part of schema identity.
    def without_ids(x):
        if isinstance(x, dict):
            return {k: without_ids(v) for k, v in x.items() if k != 'id'}
        if isinstance(x, list):
            return [without_ids(v) for v in x]
        return x
    fingerprint = hashlib.sha256(json.dumps(without_ids(schema), sort_keys=True).encode()).hexdigest()
    preamble = ['// Generated from successful real Quint 0.34.0 typed IR. DO NOT EDIT.',
                '// Representation subset: int64_t, bool, string, records, lists, tuples, sums.',
                '// int64_t is NOT the full unbounded Quint int domain.', '#pragma once',
                '#include <cstdint>', '#include <string>', '#include <string_view>',
                '#include <tuple>', '#include <type_traits>', '#include <utility>', '#include <variant>', '#include <vector>',
                'namespace semantiscope::generated {',
                f'inline constexpr std::string_view schema_id = "{fingerprint}";',
                'template<class T> struct Descriptor;']
    ending = ['template<class T, class F>', 'constexpr void reflect(T& value, F&& f) {',
              '  Descriptor<std::remove_cv_t<T>>::visit(value, std::forward<F>(f));', '}', '}']
    return '\n'.join(preamble + lines + descriptors + ending) + '\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('ir')
    parser.add_argument('output')
    parser.add_argument('--metadata')
    args = parser.parse_args()
    try:
        ir = json.loads(pathlib.Path(args.ir).read_text())
        text = generate(ir)
        pathlib.Path(args.output).write_text(text)
        if args.metadata:
            modules = {}
            for module in ir['modules']:
                aliases = {d['name']: d['type'] for d in module['declarations'] if d['kind'] == 'typedef'}
                if not {'State', 'Input', 'Result'} <= aliases.keys():
                    continue
                components = None
                if 'OwnState' in aliases:
                    components = []
                    for field in fields(aliases['State']):
                        t = field['fieldType']
                        if t['kind'] != 'const':
                            raise ValueError('composition fields must name component state types')
                        parts = t['name'].split('::')
                        owner, role = (module['name'], parts[0]) if len(parts) == 1 else parts
                        if role not in {'OwnState', 'State'}:
                            raise ValueError('composition fields must name State or OwnState roles')
                        components.append({'name': field['fieldName'], 'module': owner, 'type': role})
                    if sum(c['type'] == 'OwnState' and c['module'] == module['name'] for c in components) != 1:
                        raise ValueError('composition requires exactly one own state')
                modules[module['name']] = {'types': aliases, 'components': components}
            metadata = {'stage': ir['stage'], 'quint_version': '0.34.0',
                        'schema_id': re.search(r'schema_id = "([a-f0-9]+)"', text).group(1),
                        'modules': modules}
            pathlib.Path(args.metadata).write_text(json.dumps(metadata, indent=2) + '\n')
    except (ValueError, KeyError) as error:
        print(f'interface generation rejected input: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
