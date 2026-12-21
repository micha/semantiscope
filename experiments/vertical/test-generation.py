#!/usr/bin/env python3
"""Infrastructure checks over actual Quint typecheck output, not app verdicts."""
import copy
import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('generator', ROOT / 'generate.py')
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)
ir = json.loads((ROOT / 'generated/quint-ir.json').read_text())
assert generator.generate(ir) == (ROOT / 'generated/contracts.hpp').read_text()
checks = []
for case in ('stage', 'errors', 'missing_types', 'unsupported'):
    invalid = copy.deepcopy(ir)
    if case == 'stage':
        invalid['stage'] = 'parsing'
    elif case == 'errors':
        invalid['errors'] = [{'explanation': 'injected unsuccessful typecheck'}]
    elif case == 'missing_types':
        del invalid['types']
    else:
        declaration = next(d for d in invalid['modules'][0]['declarations'] if d['kind'] == 'typedef')
        declaration['type'] = {'kind': 'set', 'elem': {'kind': 'int'}}
    try:
        generator.generate(invalid)
    except (ValueError, KeyError) as error:
        checks.append({'case': case, 'rejected': True, 'reason': str(error)})
    else:
        raise AssertionError(f'Generator accepted {case}')
print(json.dumps({'deterministic_regeneration_matches_compiled_header': True,
                  'fail_closed_cases': checks}, indent=2))
