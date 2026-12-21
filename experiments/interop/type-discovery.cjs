'use strict';
// Public package API only. No evaluator or package source modifications.
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const cli = fs.realpathSync(execFileSync('which', ['quint'], { encoding: 'utf8' }).trim());
const packageRoot = path.resolve(path.dirname(cli), '../..');
const quint = require(packageRoot);

function load(file, moduleName) {
  file = path.resolve(file);
  const source = fs.readFileSync(file, 'utf8');
  const mainPath = quint.fileSourceResolver().lookupPath(path.dirname(file), path.basename(file));
  const parsed = quint.parse(quint.newIdGenerator(), file, mainPath, source);
  if (parsed.errors.length) throw new Error(JSON.stringify(parsed.errors, json));
  const [errors, analysis] = quint.analyzeModules(parsed.table, parsed.modules);
  if (errors.length) throw new Error(JSON.stringify(errors, json));
  const module = moduleName ? parsed.modules.find(m => m.name === moduleName) : parsed.modules.length === 1 ? parsed.modules[0] : undefined;
  if (!module) throw new Error('Select an existing module explicitly when multiple modules are present');
  const aliases = new Map(module.declarations.filter(d => d.kind === 'typedef').map(d => [d.name, d]));

  function expand(type, substitutions = new Map(), stack = []) {
    const alias = (name, args) => {
      const declaration = aliases.get(name);
      if (!declaration || !declaration.type) return undefined;
      const parameters = declaration.params || [];
      if (parameters.length !== args.length) throw new Error(`Type argument arity mismatch: ${name}`);
      if (stack.includes(name)) throw new Error(`Recursive alias unsupported: ${[...stack, name].join(' -> ')}`);
      const bindings = new Map(substitutions);
      parameters.forEach((parameter, index) => bindings.set(parameter, args[index]));
      return expand(declaration.type, bindings, [...stack, name]);
    };
    const row = r => r.kind === 'row'
      ? { kind: 'row', fields: r.fields.map(f => ({ fieldName: f.fieldName, fieldType: expand(f.fieldType, substitutions, stack) })), other: row(r.other) }
      : r.kind === 'var' ? { kind: 'var', name: r.name } : { kind: 'empty' };
    switch (type.kind) {
      case 'var': return substitutions.get(type.name) || { kind: 'var', name: type.name };
      case 'const': return alias(type.name, []) || { kind: 'const', name: type.name };
      case 'app': {
        const args = type.args.map(t => expand(t, substitutions, stack));
        return alias(type.ctor.name, args) || { kind: 'app', ctor: { kind: 'const', name: type.ctor.name }, args };
      }
      case 'rec': case 'tup': case 'sum': return { kind: type.kind, fields: row(type.fields) };
      case 'set': case 'list': return { kind: type.kind, elem: expand(type.elem, substitutions, stack) };
      case 'fun': return { kind: 'fun', arg: expand(type.arg, substitutions, stack), res: expand(type.res, substitutions, stack) };
      case 'oper': return { kind: 'oper', args: type.args.map(t => expand(t, substitutions, stack)), res: expand(type.res, substitutions, stack) };
      default: return { kind: type.kind };
    }
  }

  function summary() {
    return {
      packageRoot,
      version: require(path.join(packageRoot, 'package.json')).version,
      module: module.name,
      publicApi: ['parse', 'newIdGenerator', 'fileSourceResolver', 'analyzeModules', 'typeSchemeToString', 'typeToString'],
      errors,
      declarations: module.declarations.map(d => {
        const inferred = analysis.types.get(d.id);
        const declared = d.type || d.typeAnnotation;
        return {
          name: d.name,
          kind: d.kind,
          id: String(d.id),
          parameters: d.params,
          declared: declared && quint.typeToString(declared),
          inferred: inferred && quint.typeSchemeToString(inferred),
          quantifiedTypeVariables: inferred && [...inferred.typeVariables],
          quantifiedRowVariables: inferred && [...inferred.rowVariables],
          expanded: (declared || inferred) && expand(declared || inferred.type),
        };
      }),
    };
  }
  return { parsed, analysis, module, aliases, expand, summary };
}
function json(key, value) {
  if (typeof value === 'bigint') return String(value);
  if (value instanceof Set) return [...value];
  if (value instanceof Map) return Object.fromEntries(value);
  return value;
}
module.exports = { load, json };
if (require.main === module) {
  if (!process.argv[2]) throw new Error('usage: node type-discovery.cjs SPEC [MODULE]');
  console.log(JSON.stringify(load(process.argv[2], process.argv[3]).summary(), json, 2));
}
