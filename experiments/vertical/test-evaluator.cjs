'use strict';
// Infrastructure selftests. Application requests/results come only from Quint.
const assert = require('node:assert/strict');
const path = require('node:path');
const cp = require('node:child_process');
const { Contract, version } = require('./evaluator.cjs');
const { ModelProvider } = require('./model-provider.cjs');
const metadata = require('./generated/metadata.json');
const spec = path.join(__dirname, 'contracts.qnt');
(async () => {
  const evidence = { quint_version: version, tests: [] };
  for (const module of Object.keys(metadata.modules)) {
    const contract = new Contract(spec, module);
    let state = contract.evaluateValue('initial');
    assert.equal(contract.call('initialAccepts', [state]), true);
    const story = contract.evaluateValue('story');
    for (const input of story) {
      const outcome = contract.call('transition', [state, input]);
      assert.equal(contract.call('accepts', [state, input, outcome.result, outcome.state]), true);
      const wrongResult = { ...outcome.result, ok: !outcome.result.ok };
      assert.equal(contract.call('accepts', [state, input, wrongResult, outcome.state]), false);
      state = outcome.state;
    }
    contract.action('init');
    const generated = [];
    for (let i = 0; i < 16; i++) {
      contract.action('step');
      generated.push(contract.evaluateValue('event'));
      assert.equal(contract.evaluateValue('safe'), true);
    }
    const duplicate = new Contract(spec, module);
    duplicate.action('init');
    const repeated = [];
    for (let i = 0; i < 16; i++) { duplicate.action('step'); repeated.push(duplicate.evaluateValue('event')); }
    assert.deepEqual(generated, repeated);
    assert.throws(() => contract.call('accepts', [state, {}, {}, state]), /expected exact fields/);
    assert.throws(() => contract.call('transition', [state, { ...story[0], extra: true }]), /expected exact fields/);
    assert.throws(() => contract.call('transition', []), /arity/);
    assert.throws(() => contract.call('doesNotExist', []), /Missing/);
    evidence.tests.push({ module, story_steps: story.length, generated_steps: generated.length, deterministic_seed: 1,
      initial_predicate: 'accepted', wrong_results: 'all rejected', malformed_records: 'rejected', safe: true });
  }
  const store = new Contract(spec, 'store');
  const initial = store.evaluateValue('initial');
  const provider = new ModelProvider(store, initial);
  for (const input of store.evaluateValue('story')) {
    const before = provider.snapshot();
    const result = await provider.call(input);
    assert.equal(store.call('accepts', [before, input, result, provider.snapshot()]), true);
    assert.deepEqual(store.evaluateValue('state'), provider.snapshot());
  }
  const request = store.evaluateValue('story')[0];
  assert.throws(() => store.call('transition', [initial, { ...request, value: Number.MAX_SAFE_INTEGER + 1 }]), /safe integer/);
  assert.throws(() => store.call('transition', [initial, { ...request, value: 1.5 }]), /safe integer/);
  assert.throws(() => store.call('transition', [initial, { ...request, value: true }]), /safe integer/);
  // The raw request is round-tripped as literal IR: no escaping/string-source
  // substitution, including quotes, newlines, NUL, and non-BMP characters.
  const unusual = { ...request, op: 'unknown"\\\n\u0000😀' };
  const outcome = store.call('transition', [initial, unusual]);
  assert.equal(store.call('accepts', [initial, unusual, outcome.result, outcome.state]), true);
  evidence.tests.push({ module: 'store', authoritative_evaluator_state: true, unsafe_integer_inputs: 'rejected', literal_IR_strings: 'passed' });
  // Exercise the standalone executable provider, not only its imported class.
  const story = store.evaluateValue('story');
  const messages = [{ tag: 'Init', value: initial }, ...story.map(value => ({ tag: 'Call', value })), { tag: 'Observe' }];
  const processResult = cp.spawnSync(process.execPath, [path.join(__dirname, 'model-provider.cjs')], {
    cwd: __dirname, input: messages.map(m => JSON.stringify(m)).join('\n') + '\n', encoding: 'utf8', timeout: 15000,
  });
  assert.equal(processResult.status, 0, processResult.stderr);
  const replies = processResult.stdout.trim().split('\n').map(line => JSON.parse(line));
  assert.deepEqual(replies[0], { tag: 'Ready', value: { contract: 'store', schema_id: metadata.schema_id } });
  let expected = initial;
  for (let i = 0; i < story.length; i++) {
    const out = store.call('transition', [expected, story[i]]);
    assert.deepEqual(replies[i + 1], { tag: 'Return', value: out.result });
    expected = out.state;
  }
  assert.deepEqual(replies.at(-1), { tag: 'State', value: expected });
  assert.equal(replies.length, messages.length);
  evidence.tests.push({ module: 'store', standalone_Quint_provider_protocol: 'passed', calls: story.length });
  console.log(JSON.stringify(evidence, null, 2));
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
