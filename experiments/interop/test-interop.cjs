'use strict';
// Scenario assertions are evidence, not component-specific code in the host.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { QuintComponent, dispatch } = require('./quint-host.cjs');
const { NativeDependency, nativeOuterCall } = require('./native-wire.cjs');
const clean = value => JSON.parse(JSON.stringify(value));
const evidence = [];
const filename = name => path.join(__dirname, name);
const call = value => ({ tag: 'Call', value });
const request = (numbers, label, reject) => ({ numbers, meta: { label, reject } });

async function accumulator(bias) {
  const model = new QuintComponent(filename('accumulator.qnt'));
  const dependency = new NativeDependency(bias);
  const trace = [];
  const returns = [];
  const callerLogs = [];
  try {
    for (const input of [request([3, 4], 'alpha', false), request([-2], 'reject-after-effect', true), request([], 'after-rejection', false)]) {
      const completed = await nativeOuterCall(call(input), actual => dispatch(model, actual, dependency.exchange, event => trace.push(event)));
      returns.push(clean(completed.returned));
      callerLogs.push(completed.nativeLog);
    }
    const observed = bias === 0 ? [7, 5, 5] : [17, 25, 35];
    let total = 0;
    returns.forEach((result, i) => {
      total += observed[i];
      assert.deepEqual(result, { tag: 'Return', value: { accepted: i !== 1, note: ['alpha', 'reject-after-effect', 'after-rejection'][i], observed: observed[i], state: { calls: i + 1, total } } });
      assert.match(callerLogs[i], /NATIVE_CALLER return=/);
    });
    assert.equal(dependency.invocations, 3);
    assert.equal(model.snapshot().waiting, false);
    evidence.push({ test: `accumulator-bias-${bias}`, returns, finalState: model.snapshot(), trace, callerLogs });
  } finally {
    const log = await dependency.close();
    assert.equal((log.match(/NATIVE_DEPENDENCY calls=/g) || []).length, 3);
    evidence.push({ test: `accumulator-bias-${bias}-native`, log });
  }
  return returns;
}

async function tickets(bias) {
  const model = new QuintComponent(filename('tickets.qnt'));
  const dependency = new NativeDependency(bias);
  const trace = [];
  const request = { mode: { tag: 'Issue', value: { title: 'visitor', weight: 3 } }, audit: { labels: ['reviewed', 'nested variant'] } };
  try {
    const completed = await nativeOuterCall(call(request), actual => dispatch(model, actual, dependency.exchange, event => trace.push(event)));
    const firstCallInvocations = dependency.invocations;
    if (bias === 0) {
      assert.deepEqual(clean(completed.returned), { tag: 'Return', value: { attempts: 1, decision: { tag: 'Granted', value: { labels: request.audit.labels, ticket: 6 } }, readings: [3, 6] } });
      assert.equal(dependency.invocations, 2);
      const second = await nativeOuterCall(call({ mode: { tag: 'Cancel', value: { title: 'cancel', weight: 100 } }, audit: { labels: [] } }), actual => dispatch(model, actual, dependency.exchange, event => trace.push(event)));
      assert.deepEqual(clean(second.returned), { tag: 'Return', value: { attempts: 2, decision: { tag: 'Refused', value: { reason: 'negative native reading' } }, readings: [-94] } });
      assert.equal(dependency.invocations, 3);
      evidence.push({ test: 'tickets-persistent-second-call', returned: second.returned, nativeLog: second.nativeLog });
    } else {
      assert.deepEqual(clean(completed.returned), { tag: 'Return', value: { attempts: 1, decision: { tag: 'Refused', value: { reason: 'negative native reading' } }, readings: [-7] } });
      assert.equal(dependency.invocations, 1);
    }
    evidence.push({ test: `tickets-bias-${bias}`, returned: completed.returned, firstCallInvocations, totalInvocations: dependency.invocations, finalState: model.snapshot(), trace, nativeLog: completed.nativeLog });
  } finally {
    evidence.push({ test: `tickets-bias-${bias}-native`, log: await dependency.close() });
  }
}

async function stringsAndStrictRecords() {
  const model = new QuintComponent(filename('accumulator.qnt'));
  const dependency = new NativeDependency(0);
  const labels = ['quote"', 'backslash\\', 'literal\\n', 'line\n\t\u0000end', 'unicode ☃🙂', '\u2028line-separator\u2029paragraph-separator', '"); start({}) // ordinary data'];
  try {
    for (const label of labels) {
      const completed = await nativeOuterCall(call(request([0], label, false)), actual => dispatch(model, actual, dependency.exchange));
      assert.equal(completed.returned.value.note, label);
    }
    assert.equal(model.snapshot().calls, labels.length);
    assert.equal(dependency.invocations, labels.length);
    const before = clean(model.snapshot());
    assert.throws(() => model.start({ ...request([1], 'extra', false), extra: 1 }), /expected exact fields/);
    assert.throws(() => model.start({ numbers: [1], meta: { label: 'missing' } }), /expected exact fields/);
    assert.deepEqual(clean(model.snapshot()), before);
    assert.equal(dependency.invocations, labels.length);
    evidence.push({ test: 'literal-ir-string-roundtrip-and-strict-records', labels, finalState: model.snapshot(), nativeInvocations: dependency.invocations });
  } finally {
    evidence.push({ test: 'literal-ir-string-roundtrip-native-log', log: await dependency.close() });
  }
}

async function negativesAndStandalone() {
  const model = new QuintComponent(filename('accumulator.qnt'));
  const dependency = new NativeDependency(0);
  try {
    await assert.rejects(dispatch(model, call(request([1], 'bad-type', 'false')), dependency.exchange), /expected boolean/);
    await assert.rejects(dispatch(model, call(request([Number.MAX_SAFE_INTEGER + 1], 'bad-int', false)), dependency.exchange), /expected safe integer/);
    assert.equal(model.snapshot().calls, 0);
    assert.equal(dependency.invocations, 0);
    // Evaluating a step and its yielded data alone does not call native code.
    model.start(request([9], 'standalone', false));
    const yielded = model.yielded();
    assert.equal(yielded.tag, 'Call');
    assert.equal(dependency.invocations, 0);
    assert.equal(model.snapshot().waiting, true);
    evidence.push({ test: 'standalone-is-not-composition', yielded, nativeInvocations: 0, state: model.snapshot() });
  } finally {
    const log = await dependency.close();
    assert.equal(log, '');
    evidence.push({ test: 'invalid-input-and-standalone-native-log', log });
  }
  const broken = new QuintComponent(filename('accumulator.qnt'));
  const dep = new NativeDependency(0);
  try {
    // Deliberate test-only corruption AFTER executing the real native effect.
    await assert.rejects(dispatch(broken, call(request([8], 'bad-reply', false)), async envelope => {
      const actual = await dep.exchange(envelope);
      actual.value.value = 'not-an-int';
      return actual;
    }), /expected safe integer/);
    const state = broken.snapshot();
    assert.equal(dep.invocations, 1);
    assert.equal(state.waiting, true);
    assert.equal(state.calls, 1);
    assert.equal(state.total, 0);
    evidence.push({ test: 'invalid-native-reply-no-rollback', state, nativeInvocations: dep.invocations });
  } finally {
    const log = await dep.close();
    assert.match(log, /calls=1 total=8/);
    evidence.push({ test: 'invalid-native-reply-native-log', log });
  }
  const other = new QuintComponent(filename('tickets.qnt'));
  assert.throws(() => other.start({ mode: { tag: 'NotAConstructor', value: {} }, audit: { labels: [] } }), /unknown variant/);
  assert.equal(other.snapshot().attempts, 0);
}

(async () => {
  const baseline = await accumulator(0);
  const changed = await accumulator(10);
  assert.notDeepEqual(baseline, changed, 'Changing actual native implementation configuration must affect Quint results');
  await tickets(0);
  await tickets(-10);
  await stringsAndStrictRecords();
  await negativesAndStandalone();
  fs.writeFileSync(filename('interop-evidence.json'), JSON.stringify({ quint: require('./quint-host.cjs').quintRoot, evidence }, null, 2) + '\n');
  console.log('PASS: native -> Quint -> persistent native -> Quint -> native, 2 models, native-result sensitivity, persistent state, rejection without rollback, typed negative cases, standalone/effect separation');
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
