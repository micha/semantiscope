'use strict';
// Disposable, generic protocol adapter. No application field names or expected results.
const fs = require('node:fs');
const path = require('node:path');
const cp = require('node:child_process');
const quintRoot = process.env.QUINT_PACKAGE || path.dirname(path.dirname(path.dirname(
  fs.realpathSync(cp.execFileSync('which', ['quint'], { encoding: 'utf8' }).trim()))));
const q = require(quintRoot);
// Internal imports are intentional: the public package root has no evaluator.
const { Evaluator } = require(path.join(quintRoot, 'dist/src/runtime/impl/evaluator'));
const { newRng } = require(path.join(quintRoot, 'dist/src/rng'));
const { newTraceRecorder } = require(path.join(quintRoot, 'dist/src/runtime/trace'));

function fail(message) { throw new Error(message); }
function object(value) { return value !== null && typeof value === 'object' && !Array.isArray(value); }
function exactKeys(value, keys, where) {
  if (!object(value) || Object.keys(value).sort().join('\0') !== [...keys].sort().join('\0')) {
    fail(`${where}: expected exact fields ${keys.join(', ')}`);
  }
}
function rowFields(row) {
  if (row.kind === 'empty') return [];
  if (row.kind !== 'row') fail('Open/polymorphic rows are unsupported');
  return [...row.fields, ...rowFields(row.other)];
}

class QuintComponent {
  constructor(filename, moduleName) {
    this.filename = path.resolve(filename);
    this.idGen = q.newIdGenerator();
    const sourcePath = q.fileSourceResolver(new Map()).lookupPath(path.dirname(this.filename), path.basename(this.filename));
    this.parsed = q.parse(this.idGen, sourcePath.toSourceName(), sourcePath, fs.readFileSync(this.filename, 'utf8'));
    if (this.parsed.errors.length) fail(`Parse: ${JSON.stringify(this.parsed.errors)}`);
    const [errors, analysis] = q.analyzeModules(this.parsed.table, this.parsed.modules);
    if (errors.length) fail(`Analysis: ${JSON.stringify(errors, (_, x) => typeof x === 'bigint' ? String(x) : x)}`);
    this.analysis = analysis;
    this.module = moduleName ? this.parsed.modules.find(m => m.name === moduleName) : this.parsed.modules.at(-1);
    if (!this.module) fail('Module not found');
    this.declarations = new Map(this.module.declarations.map(d => [d.name, d]));
    this.aliases = new Map(this.module.declarations.filter(d => d.kind === 'typedef' && d.type).map(d => [d.name, d.type]));
    this.parsed.resolver.switchToModule(this.module.name);
    const rng = newRng(1n);
    this.evaluator = new Evaluator(this.parsed.table, newTraceRecorder(0, rng), rng);
    this.startType = this.typeOf('start');
    this.resumeType = this.typeOf('resume');
    this.outType = this.typeOf('out');
    if (this.startType.kind !== 'oper' || this.startType.args.length !== 1 || this.startType.res.kind !== 'bool') fail('start must be unary action');
    if (this.resumeType.kind !== 'oper' || this.resumeType.args.length !== 1 || this.resumeType.res.kind !== 'bool') fail('resume must be unary action');
    const out = this.resolve(this.outType);
    if (out.kind !== 'sum') fail('out must be Call/Return sum');
    const yields = rowFields(out.fields);
    if (yields.length !== 2 || !yields.some(f => f.fieldName === 'Call') || !yields.some(f => f.fieldName === 'Return')) fail('out must be Call/Return sum');
    this.requestType = this.startType.args[0];
    this.replyType = this.resumeType.args[0];
    this.action('init');
  }
  typeOf(name) {
    const declaration = this.declarations.get(name);
    const scheme = declaration && this.analysis.types.get(declaration.id);
    if (!scheme || scheme.typeVariables.size || scheme.rowVariables.size) fail(`Missing or polymorphic declaration: ${name}`);
    return scheme.type;
  }
  resolve(type, seen = new Set()) {
    if (type.kind !== 'const') return type;
    if (seen.has(type.name) || !this.aliases.has(type.name)) fail(`Unresolved/recursive type: ${type.name}`);
    return this.resolve(this.aliases.get(type.name), new Set([...seen, type.name]));
  }
  node(kind, fields) { return { id: this.idGen.nextId(), kind, ...fields }; }
  app(opcode, args) { return this.node('app', { opcode, args }); }
  // Validate against discovered types and build literal IR, NEVER interpolate data
  // into source: Quint 0.34 strings do not share JSON's escape interpretation.
  encode(value, type, where = '$') {
    const t = this.resolve(type);
    switch (t.kind) {
      case 'int':
        if (!Number.isSafeInteger(value)) fail(`${where}: expected safe integer`);
        return this.node('int', { value: BigInt(value) });
      case 'bool':
        if (typeof value !== 'boolean') fail(`${where}: expected boolean`);
        return this.node('bool', { value });
      case 'str':
        if (typeof value !== 'string') fail(`${where}: expected string`);
        return this.node('str', { value });
      case 'list':
        if (!Array.isArray(value)) fail(`${where}: expected list`);
        return this.app('List', value.map((v, i) => this.encode(v, t.elem, `${where}[${i}]`)));
      case 'rec': {
        const fields = rowFields(t.fields);
        exactKeys(value, fields.map(f => f.fieldName), where);
        return this.app('Rec', fields.flatMap(f => [this.node('str', { value: f.fieldName }), this.encode(value[f.fieldName], f.fieldType, `${where}.${f.fieldName}`)]));
      }
      case 'sum': {
        exactKeys(value, ['tag', 'value'], where);
        const field = rowFields(t.fields).find(f => f.fieldName === value.tag);
        if (!field) fail(`${where}: unknown variant ${value.tag}`);
        return this.app(field.fieldName, [this.encode(value.value, field.fieldType, `${where}.${field.fieldName}`)]);
      }
      default: fail(`${where}: unsupported boundary type ${t.kind}`);
    }
  }
  decode(expr) {
    if (['bool', 'str'].includes(expr.kind)) return expr.value;
    if (expr.kind === 'int') {
      const n = Number(expr.value);
      if (!Number.isSafeInteger(n) || BigInt(n) !== expr.value) fail('Unsafe integer output');
      return n;
    }
    if (expr.kind !== 'app') fail(`Unsupported output expression ${expr.kind}`);
    if (expr.opcode === 'List') return expr.args.map(e => this.decode(e));
    if (expr.opcode === 'Rec') {
      const result = Object.create(null);
      for (let i = 0; i < expr.args.length; i += 2) result[expr.args[i].value] = this.decode(expr.args[i + 1]);
      return result;
    }
    if (expr.opcode === 'variant') return { tag: expr.args[0].value, value: this.decode(expr.args[1]) };
    fail(`Unsupported output operator ${expr.opcode}`);
  }
  evaluate(source) {
    const result = typeof source === 'string'
      ? q.parseExpressionOrDeclaration(source, '<host>', this.idGen, this.parsed.sourceMap)
      : { kind: 'expr', expr: source };
    if (result.kind !== 'expr') fail('Expected expression');
    q.walkExpression(this.parsed.resolver, result.expr);
    if (this.parsed.resolver.errors.length) fail(`Resolution failed: ${source}`);
    const [errors] = q.analyzeInc(this.analysis, this.parsed.table, [{
      kind: 'def', qualifier: 'action', name: 'q::input', expr: result.expr, id: this.idGen.nextId(),
    }]);
    if (errors.length) fail(`Expression analysis failed: ${source}`);
    this.evaluator.updateTable(this.parsed.table);
    const value = this.evaluator.evaluate(result.expr);
    if (value.isLeft()) fail(`Evaluation: ${value.value.message}`);
    return this.decode(value.value);
  }
  action(source) {
    if (this.evaluate(source) !== true) fail(`Action disabled: ${source}`);
    const [shifted, missing] = this.evaluator.replShift();
    if (!shifted || missing.length) fail(`Incomplete action: ${missing.join(',')}`);
    // No callback exists inside evaluation. Effects run only after this commit.
  }
  start(request) { this.action(this.app('start', [this.encode(request, this.requestType)])); }
  resume(reply) { this.action(this.app('resume', [this.encode(reply, this.replyType)])); }
  yielded() {
    const value = this.evaluate('out');
    this.encode(value, this.outType); // Also validate outbound values.
    return value;
  }
  snapshot() {
    // Discover all model variables; no special application snapshot projection.
    return Object.fromEntries([...this.declarations.values()].filter(d => d.kind === 'var').map(d => [d.name, this.evaluate(d.name)]));
  }
}

async function dispatch(component, envelope, dependency, trace = () => {}, maxYields = 32) {
  exactKeys(envelope, ['tag', 'value'], 'outer envelope');
  if (envelope.tag !== 'Call') fail('Expected outer Call');
  component.start(envelope.value);
  trace({ phase: 'start-committed', state: component.snapshot() });
  for (let i = 0; i < maxYields; i++) {
    const yielded = component.yielded();
    trace({ phase: 'yield', envelope: yielded });
    if (yielded.tag === 'Return') return yielded;
    if (yielded.tag !== 'Call') fail('Expected Call or Return');
    // This is real execution, never a callback from simulation/model checking.
    const reply = await dependency(yielded);
    trace({ phase: 'native-reply', envelope: reply });
    exactKeys(reply, ['tag', 'value'], 'dependency envelope');
    if (reply.tag !== 'Return') fail('Expected dependency Return');
    component.resume(reply.value);
    trace({ phase: 'resume-committed', state: component.snapshot() });
  }
  fail('Yield limit exceeded; no rollback is attempted');
}
module.exports = { QuintComponent, dispatch, quintRoot };
