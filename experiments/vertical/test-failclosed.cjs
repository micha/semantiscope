'use strict';
// Infrastructure-error controls through the SAME validator, not app verdicts.
const fs=require('node:fs');
const path=require('node:path');
const {Contract}=require('./evaluator.cjs');
const {validate}=require('./validator.cjs');
const base=__dirname,out=path.resolve(process.argv[2]||path.join(base,'evidence/main'));
if(!out.startsWith(base+path.sep))throw new Error('Output must stay inside vertical');
fs.mkdirSync(out,{recursive:true});
async function main(){
  const story=new Contract(path.join(base,'contracts.qnt'),'store').evaluateValue('story');
  const cases=[
    {label:'unavailable-provider',module:'store',providerCommand:[path.join(base,'does-not-exist')]},
    {label:'malformed-protocol',module:'store',providerCommand:[process.execPath,path.join(base,'fault-endpoint.cjs'),'protocol','store']},
    {label:'stale-generated-schema',module:'store',providerCommand:[process.execPath,path.join(base,'fault-endpoint.cjs'),'schema','store']},
    {label:'evaluator-resolution-error',module:'unknown_contract'}
  ];
  const results=[];
  for(const test of cases){
    const report=await validate({...test,provider:'native',inputs:story,output:path.join(out,`failclosed-${test.label}.json`)});
    results.push({label:test.label,status:report.status,error:report.error});
    if(report.status!=='infrastructure_error')throw new Error('Infrastructure error did not fail closed: '+test.label);
  }
  fs.writeFileSync(path.join(out,'failclosed-summary.json'),JSON.stringify({expected_errors:4,observed_errors:results.length,unexpected_passes:0,results},null,2)+'\n');
  console.log('PASS: four unavailable/protocol/schema/evaluator controls fail closed');
}
main().catch(error=>{console.error(error.stack);process.exitCode=1;});
