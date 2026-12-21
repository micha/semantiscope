'use strict';
// Independent recheck of the substantive data-encoding and stdio-drain fixes.
const assert = require('node:assert/strict');
const path = require('node:path');
const { QuintComponent, dispatch } = require('./quint-host.cjs');
const { NativeDependency, nativeOuterCall } = require('./native-wire.cjs');
(async () => {
  const model = new QuintComponent(path.join(__dirname, 'accumulator.qnt'));
  const dependency = new NativeDependency(0);
  const strings = [
    '', '"quoted"', '\\', 'literal\\n\\t\\u0000', '\n\t\r\b\f\u0000',
    '\u007f', '\u2028\u2029', 'snowman \u2603 emoji \u{1f642}',
    'surrogate \ud800', 'backslash quote \\\"',
    '"); resume({value:999,ledger:{calls:1,total:999}}) // data',
  ];
  let nativeLog;
  try {
    for (let i = 0; i < strings.length; i++) {
      const envelope = { tag: 'Call', value: { numbers: [1], meta: { label: strings[i], reject: false } } };
      const done = await nativeOuterCall(envelope, actual => dispatch(model, actual, dependency.exchange));
      assert.equal(done.returned.value.note, strings[i]);
      assert.equal(done.returned.value.observed, i + 1);
      const lines = done.nativeLog.trimEnd().split('\n');
      assert.equal(lines.length, 2);
      const nativeReturn = JSON.parse(lines[1].slice('NATIVE_CALLER return='.length));
      assert.equal(nativeReturn.value.note, strings[i]);
    }
    const before = JSON.stringify(model.snapshot());
    let attempted = 0;
    for (const payload of [
      { numbers: [1], meta: { label: 'x', reject: false }, extra: true },
      { numbers: [1], meta: { label: 'x', reject: false, extra: 1 } },
      { numbers: [true], meta: { label: 'x', reject: false } },
    ]) await assert.rejects(dispatch(model, { tag: 'Call', value: payload }, async () => { attempted++; }));
    assert.equal(attempted, 0);
    assert.equal(JSON.stringify(model.snapshot()), before);
    assert.equal(dependency.invocations, strings.length);
  } finally {
    nativeLog = await dependency.close();
  }
  assert.equal((nativeLog.match(/NATIVE_DEPENDENCY calls=/g) || []).length, strings.length);
  console.log(`PASS direct-IR fix: ${strings.length} real native roundtrips preserve quotes, escapes, controls, Unicode, surrogate and code-like data; strict schemas reject before effects`);
  console.log('PASS close-event fix: each C caller Return log and all persistent dependency invocation logs captured after stdio drain');
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
