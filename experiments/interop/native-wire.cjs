'use strict';
// Reusable newline protocol transport. No application schema or result predicates.
const { spawn } = require('node:child_process');
const path = require('node:path');
const binary = path.join(__dirname, 'native');

class Lines {
  constructor(stream) {
    this.queue = [];
    this.waiter = null;
    this.closed = false;
    this.buffer = '';
    const finish = error => {
      if (this.closed) return;
      this.closed = true;
      this.error = error || new Error('Protocol stream closed');
      if (this.waiter) { this.waiter.reject(this.error); this.waiter = null; }
    };
    // JSON strings may contain raw Unicode U+2028/U+2029. Node readline treats
    // those as terminators, so frame this protocol ONLY on literal ASCII LF.
    stream.setEncoding('utf8');
    stream.on('data', chunk => {
      if (this.closed) return;
      this.buffer += chunk;
      let index;
      while ((index = this.buffer.indexOf('\n')) !== -1) {
        const line = this.buffer.slice(0, index).replace(/\r$/, '');
        this.buffer = this.buffer.slice(index + 1);
        if (this.waiter) { const done = this.waiter; this.waiter = null; done.resolve(line); }
        else this.queue.push(line);
      }
    });
    stream.once('end', () => finish(this.buffer ? new Error('Incomplete protocol line') : undefined));
    stream.once('error', finish);
    stream.once('close', () => finish());
  }
  async next() {
    if (this.queue.length) return this.queue.shift();
    if (this.closed) throw this.error;
    if (this.waiter) throw new Error('Concurrent protocol reads forbidden');
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { this.waiter = null; reject(new Error('Protocol timeout')); }, 10000);
      this.waiter = {
        resolve: value => { clearTimeout(timer); resolve(value); },
        reject: error => { clearTimeout(timer); reject(error); },
      };
    });
  }
}
function processFor(args) {
  const process = spawn(binary, args, { stdio: ['pipe', 'pipe', 'pipe'] });
  const lines = new Lines(process.stdout);
  let stderr = '';
  process.stderr.on('data', b => { stderr += b; });
  const exited = new Promise((resolve, reject) => {
    process.once('error', reject);
    // 'close', unlike 'exit', waits until stdout/stderr have drained.
    process.once('close', (code, signal) => code === 0 ? resolve() : reject(new Error(`Native exit ${code}/${signal}: ${stderr}`)));
  });
  return { process, lines, exited, stderr: () => stderr };
}
class NativeDependency {
  constructor(bias) {
    this.child = processFor(['dependency', String(bias)]);
    this.invocations = 0;
    this.exchange = this.exchange.bind(this);
  }
  async exchange(envelope) {
    this.invocations++;
    this.child.process.stdin.write(JSON.stringify(envelope) + '\n');
    return JSON.parse(await this.child.lines.next());
  }
  async close() { this.child.process.stdin.end(); await this.child.exited; return this.child.stderr(); }
}
async function nativeOuterCall(envelope, handle) {
  const child = processFor(['caller', JSON.stringify(envelope)]);
  try {
    const actual = JSON.parse(await child.lines.next());
    const returned = await handle(actual);
    child.process.stdin.end(JSON.stringify(returned) + '\n');
    await child.exited;
    return { returned, nativeLog: child.stderr() };
  } catch (error) {
    child.process.kill();
    await child.exited.catch(() => {});
    throw error;
  }
}
module.exports = { NativeDependency, nativeOuterCall };
