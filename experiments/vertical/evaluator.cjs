'use strict';
// Generic Quint 0.34.0 evaluator boundary. All data is typed literal IR, never
// interpolated source. Runtime imports are pinned internal APIs, not a public ABI.
const fs = require('node:fs');
const path = require('node:path');
const cp = require('node:child_process');
const quintRoot = process.env.QUINT_PACKAGE || path.dirname(path.dirname(path.dirname(
  fs.realpathSync(cp.execFileSync('which', ['quint'], { encoding: 'utf8' }).trim()))));
const version = require(path.join(quintRoot, 'package.json')).version;
if (version !== '0.34.0') throw new Error(`Unsupported Quint runtime ${version}; expected pinned 0.34.0`);
const q = require(quintRoot);
const { Evaluator } = require(path.join(quintRoot, 'dist/src/runtime/impl/evaluator'));
const { newRng } = require(path.join(quintRoot, 'dist/src/rng'));
const { newTraceRecorder } = require(path.join(quintRoot, 'dist/src/runtime/trace'));
function fail(message) { throw new Error(message); }
function rowFields(row) {
  if (row.kind === 'empty') return [];
  if (row.kind !== 'row') fail('Open/polymorphic rows unsupported');
  return [...row.fields, ...rowFields(row.other)];
}
function exactKeys(value, keys, where = '$') {
  if (!value || typeof value !== 'object' || Array.isArray(value) ||
      Object.keys(value).sort().join('\0') !== [...keys].sort().join('\0'))
    fail(`${where}: expected exact fields ${keys.join(', ')}`);
}
class Contract {
  constructor(filename, moduleName, seed = 1) {
    this.filename = path.resolve(filename);
    this.idGen = q.newIdGenerator();
    const sourcePath = q.fileSourceResolver(new Map()).lookupPath(path.dirname(this.filename), path.basename(this.filename));
    this.parsed = q.parse(this.idGen, sourcePath.toSourceName(), sourcePath, fs.readFileSync(this.filename, 'utf8'));
    if (this.parsed.errors.length) fail(`Parse: ${this.json(this.parsed.errors)}`);
    const [errors, analysis] = q.analyzeModules(this.parsed.table, this.parsed.modules);
    if (errors.length) fail(`Analysis: ${this.json(errors)}`);
    this.analysis = analysis;
    this.module = this.parsed.modules.find(m => m.name === moduleName);
    if (!this.module) fail(`No module ${moduleName}`);
    this.declarations = new Map(this.module.declarations.map(d => [d.name, d]));
    this.aliases = new Map(this.parsed.modules.flatMap(m => m.declarations
      .filter(d => d.kind === 'typedef' && d.type).map(d => [`${m.name}::${d.name}`, d.type])));
    this.parsed.resolver.switchToModule(this.module.name);
    const rng = newRng(BigInt(seed));
    this.evaluator = new Evaluator(this.parsed.table, newTraceRecorder(0, rng), rng);
  }
  json(value) { return JSON.stringify(value, (_, v) => typeof v === 'bigint' ? String(v) : v); }
  expand(type, context = this.module.name, seen = new Set()) {
    if (type.kind === 'const') {
      const key = type.name.includes('::') ? type.name : `${context}::${type.name}`;
      if (!this.aliases.has(key) || seen.has(key)) fail(`Unresolved/recursive type ${key}`);
      return this.expand(this.aliases.get(key), key.split('::')[0], new Set([...seen, key]));
    }
    if (['rec', 'sum', 'tup'].includes(type.kind)) return { ...type, fields: {
      kind: 'row', fields: rowFields(type.fields).map(f => ({ ...f, fieldType: this.expand(f.fieldType, context, seen) })), other: { kind: 'empty' },
    } };
    if (['list', 'set'].includes(type.kind)) return { ...type, elem: this.expand(type.elem, context, seen) };
    if (type.kind === 'oper') return { ...type, args: type.args.map(t => this.expand(t, context, seen)), res: this.expand(type.res, context, seen) };
    return type;
  }
  typeOf(name) {
    const d = this.declarations.get(name);
    const scheme = d && this.analysis.types.get(d.id);
    if (!d || (scheme && (scheme.typeVariables.size || scheme.rowVariables.size))) fail(`Missing/polymorphic declaration ${name}`);
    const type = d.typeAnnotation || d.type || (scheme && scheme.type);
    if (!type) fail(`Missing type ${name}`);
    // Preserve declared alias provenance: Quint's partially expanded inferred
    // records can contain an imported module's unqualified nested aliases.
    return this.expand(type);
  }
  node(kind, fields) { return { id: this.idGen.nextId(), kind, ...fields }; }
  app(opcode, args) { return this.node('app', { opcode, args }); }
  encode(value, type, where = '$') {
    const t = this.expand(type);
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
      case 'list': case 'set': case 'tup': {
        if (!Array.isArray(value)) fail(`${where}: expected array`);
        const ts = t.kind === 'tup' ? rowFields(t.fields).map(f => f.fieldType) : value.map(() => t.elem);
        if (ts.length !== value.length) fail(`${where}: tuple arity`);
        return this.app({ list: 'List', set: 'Set', tup: 'Tup' }[t.kind], value.map((v, i) => this.encode(v, ts[i], `${where}[${i}]`)));
      }
      case 'rec': {
        const fields = rowFields(t.fields);
        exactKeys(value, fields.map(f => f.fieldName), where);
        return this.app('Rec', fields.flatMap(f => [this.node('str', { value: f.fieldName }), this.encode(value[f.fieldName], f.fieldType, `${where}.${f.fieldName}`)]));
      }
      case 'sum': {
        exactKeys(value, ['tag', 'value'], where);
        const f = rowFields(t.fields).find(f => f.fieldName === value.tag);
        if (!f) fail(`${where}: unknown variant ${value.tag}`);
        return this.app(f.fieldName, [this.encode(value.value, f.fieldType, `${where}.${f.fieldName}`)]);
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
    if (expr.kind !== 'app') fail(`Unsupported output ${expr.kind}`);
    if (['List', 'Set', 'Tup'].includes(expr.opcode)) return expr.args.map(e => this.decode(e));
    if (expr.opcode === 'Rec') {
      const result = {};
      for (let i = 0; i < expr.args.length; i += 2) {
        Object.defineProperty(result, expr.args[i].value, { value: this.decode(expr.args[i + 1]), enumerable: true, writable: true });
      }
      return result;
    }
    if (expr.opcode === 'variant') return { tag: expr.args[0].value, value: this.decode(expr.args[1]) };
    fail(`Unsupported output operator ${expr.opcode}`);
  }
  evaluate(expr) {
    q.walkExpression(this.parsed.resolver, expr);
    if (this.parsed.resolver.errors.length) fail(`Resolution: ${this.json(this.parsed.resolver.errors)}`);
    const [errors] = q.analyzeInc(this.analysis, this.parsed.table, [{
      kind: 'def', qualifier: 'action', name: 'boundary::input', expr, id: this.idGen.nextId(),
    }]);
    if (errors.length) fail(`Expression analysis: ${this.json(errors)}`);
    this.evaluator.updateTable(this.parsed.table);
    const result = this.evaluator.evaluate(expr);
    if (result.isLeft()) fail(`Evaluation: ${result.value.message}`);
    return this.decode(result.value);
  }
  evaluateValue(name) {
    const t = this.typeOf(name);
    if (t.kind === 'oper') fail(`${name}: expected value`);
    const result = this.evaluate(this.node('name', { name }));
    this.encode(result, t);
    return result;
  }
  call(name, args = []) {
    const t = this.typeOf(name);
    if (t.kind !== 'oper' || args.length !== t.args.length) fail(`${name}: operator arity mismatch`);
    const result = this.evaluate(this.app(name, args.map((v, i) => this.encode(v, t.args[i]))));
    this.encode(result, t.res);
    return result;
  }
  action(name, args = []) {
    const t = this.typeOf(name);
    const result = t.kind === 'oper' ? this.call(name, args) : this.evaluateValue(name);
    if (result !== true) fail(`Action disabled ${name}`);
    const [shifted, missing] = this.evaluator.replShift();
    if (!shifted || missing.length) fail(`Incomplete action ${name}: ${missing.join(',')}`);
    return true;
  }
  snapshot() {
    return Object.fromEntries([...this.declarations.values()].filter(d => d.kind === 'var').map(d => [d.name, this.evaluateValue(d.name)]));
  }
}
module.exports = { Contract, exactKeys, rowFields, quintRoot, version };
