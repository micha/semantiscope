'use strict';
// Reproducibility cross-check, NOT a behavioral conformance oracle.
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const base=__dirname;
const a=path.resolve(process.argv[2]||path.join(base,'evidence/main'));
const b=path.resolve(process.argv[3]||path.join(base,'evidence/final-independent'));
const read=file=>JSON.parse(fs.readFileSync(file,'utf8'));
const left=read(path.join(a,'summary.json')),right=read(path.join(b,'summary.json'));
assert.deepEqual(left.source_sha256,right.source_sha256);
assert.equal(left.native_binary_sha256,right.native_binary_sha256);
assert.equal(left.mutant_binary_sha256,right.mutant_binary_sha256);
assert.deepEqual(left.counts,right.counts);
assert.equal(left.runs.length,right.runs.length);
for(let i=0;i<left.runs.length;i++){
  const {output:lo,...lr}=left.runs[i],{output:ro,...rr}=right.runs[i];
  assert.deepEqual(lr,rr);
  assert.deepEqual(read(lo),read(ro));
}
assert.deepEqual(read(path.join(a,'failclosed-summary.json')),read(path.join(b,'failclosed-summary.json')));
const result={source_hashes_identical:true,native_binaries_identical:true,run_reports_identical:left.runs.length,
  failclosed_reports_identical:4,counts:left.counts};
fs.writeFileSync(path.join(base,'evidence/crosscheck.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(result));
