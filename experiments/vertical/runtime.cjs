'use strict';
// Normal binding/execution infrastructure: no model rules or application names.
const cp = require('node:child_process');
const readline = require('node:readline');
const path = require('node:path');
const fs = require('node:fs');
const crypto = require('node:crypto');
const clone = x => structuredClone(x);
function exact(value, keys) {
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).sort().join('\0') !== [...keys].sort().join('\0')) throw new Error('Malformed protocol object');
}
function envelope(message, tag) {
  exact(message, ['tag','value']);
  if (message.tag !== tag) throw new Error(`Expected ${tag}, received ${message.tag}`);
  return message.value;
}
class NativeEndpoint {
  constructor(command, module) {
    this.command = command;
    this.module = module;
    this.stderr = '';
    this.lines = [];
    this.pending = null;
    this.failure = null;
    this.process = cp.spawn(command[0], command.slice(1), {cwd: __dirname, stdio:['pipe','pipe','pipe']});
    this.process.stderr.on('data', data => { this.stderr += data; });
    this.reader = readline.createInterface({input:this.process.stdout, crlfDelay:Infinity});
    this.reader.on('line', line => {
      if (line.length > 1048576) return this.fail(new Error('Native frame too large'));
      if (this.pending) { const pending=this.pending;this.pending=null;clearTimeout(pending.timer);pending.resolve(line); }
      else this.lines.push(line);
    });
    this.process.on('error', error => this.fail(error));
    this.process.on('exit', (code,signal) => this.fail(new Error(`Native exited code=${code} signal=${signal}: ${this.stderr}`)));
    this.process.stdin.on('error', error => this.fail(error));
  }
  fail(error) {
    this.failure ??= error;
    if (this.pending) { const pending=this.pending;this.pending=null;clearTimeout(pending.timer);pending.reject(error); }
  }
  async read() {
    let line;
    if(this.lines.length) line=this.lines.shift();
    else {
      if(this.failure) throw this.failure;
      line=await new Promise((resolve,reject)=>{this.pending={resolve,reject,timer:setTimeout(()=>{this.pending=null;reject(new Error('Native reply timeout'));},10000)};});
    }
    return JSON.parse(line);
  }
  send(message) {
    if(this.failure) throw this.failure;
    this.process.stdin.write(JSON.stringify(message)+'\n');
  }
  async initialize(state, schemaId) {
    this.send({tag:'Init',value:state});
    const ready=envelope(await this.read(),'Ready');
    exact(ready,['contract','schema_id']);
    if(ready.contract!==this.module || ready.schema_id!==schemaId) throw new Error('Native generated schema/contract identity mismatch');
    this.identity={kind:'compiled-native',module:this.module,command:this.command,schema_id:ready.schema_id,
      binary_sha256:crypto.createHash('sha256').update(fs.readFileSync(this.command[0])).digest('hex')};
  }
  async call(input, dependency) {
    this.send({tag:'Call',value:input});
    for(let i=0;i<64;i++) {
      const message=await this.read();
      exact(message,['tag','value']);
      if(message.tag==='Return') return message.value;
      if(message.tag!=='Call' || !dependency) throw new Error('Unexpected/unbound native dependency Call');
      const result=await dependency(message.value);
      this.send({tag:'Return',value:result});
    }
    throw new Error('Native dependency-call bound exceeded');
  }
  async snapshot() { this.send({tag:'Observe'});return envelope(await this.read(),'State'); }
  close() { this.reader.close();this.process.stdin.destroy();this.process.kill(); }
}
class Runtime {
  constructor(components, bindings, observer=null) {
    this.components=components;this.bindings=bindings;this.observer=observer;
  }
  async snapshot() {
    return Object.fromEntries(await Promise.all(Object.entries(this.components).map(async ([name,c])=>[name,await c.snapshot()])));
  }
  async invoke(instance,input,stack=[]) {
    if(stack.includes(instance) || !this.components[instance]) throw new Error('Cyclic/unknown component binding');
    const component=this.components[instance];
    const before=this.observer?await component.snapshot():undefined;
    const result=await component.call(input, async request=>{
      const provider=this.bindings[instance];
      if(!provider) throw new Error(`Unbound dependency of ${instance}`);
      return this.invoke(provider,request,[...stack,instance]);
    });
    if(this.observer) await this.observer({instance,input:clone(input),before,result:clone(result),after:await component.snapshot()});
    return result;
  }
  async call(instance,input) { return this.invoke(instance,input); }
  close() { for(const c of Object.values(this.components)) c.close?.(); }
}
module.exports={NativeEndpoint,Runtime,exact,envelope,clone};
