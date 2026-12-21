'use strict';
// Executable Quint provider: retained state is owned by the evaluator's model
// variables and changed only by fully committed Quint actions. No host algorithm.
const { Contract, exactKeys } = require('./evaluator.cjs');
const path = require('node:path');
class ModelProvider {
  constructor(contractOrFile, initial, moduleName = 'store') {
    this.contract = contractOrFile instanceof Contract ? contractOrFile
      : new Contract(contractOrFile || path.join(__dirname, 'contracts.qnt'), moduleName);
    this.contract.action('initialize', [initial === undefined ? this.contract.evaluateValue('initial') : initial]);
  }
  async call(input) {
    this.contract.action('execute', [input]);
    return this.contract.evaluateValue('result');
  }
  snapshot() { return this.contract.evaluateValue('state'); }
}
module.exports = { ModelProvider };
if (require.main === module) {
  const readline = require('node:readline');
  let provider;
  let chain = Promise.resolve();
  const lines = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  lines.on('line', line => { chain = chain.then(async () => {
    const msg = JSON.parse(line);
    if (msg.tag === 'Init') {
      exactKeys(msg, ['tag', 'value']);
      if (provider) throw new Error('Already initialized');
      provider = new ModelProvider(path.join(__dirname, 'contracts.qnt'), msg.value);
      const metadata = require('./generated/metadata.json');
      console.log(JSON.stringify({ tag: 'Ready', value: { contract: 'store', schema_id: metadata.schema_id } }));
    } else if (msg.tag === 'Call') {
      exactKeys(msg, ['tag', 'value']);
      if (!provider) throw new Error('Not initialized');
      console.log(JSON.stringify({ tag: 'Return', value: await provider.call(msg.value) }));
    } else if (msg.tag === 'Observe') {
      exactKeys(msg, ['tag']);
      if (!provider) throw new Error('Not initialized');
      console.log(JSON.stringify({ tag: 'State', value: provider.snapshot() }));
    } else throw new Error('Unknown envelope');
  }).catch(error => { console.error(error.stack); process.exitCode = 1; lines.close(); process.stdin.destroy(); }); });
}
