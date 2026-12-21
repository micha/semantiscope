#!/usr/bin/env node
'use strict';
// Experiment orchestration only. Inputs come from Quint, verdicts from validator.
// This file selects bindings/defects and checks experimental detection locations;
// it contains no allowed application-state/result logic.
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const {Contract,version}=require('./evaluator.cjs');
const {validate}=require('./validator.cjs');
const base=__dirname;
const out=path.resolve(process.argv[2]||path.join(base,'evidence/main'));
if(out!==base&&!out.startsWith(base+path.sep))throw new Error('Evidence must remain inside vertical');
fs.mkdirSync(out,{recursive:true});
const digest=value=>crypto.createHash('sha256').update(value).digest('hex');
const hashFile=file=>digest(fs.readFileSync(path.join(base,file)));
async function main(){
  const histories={};
  for(const module of ['store','dml','bank']){
    const c=new Contract(path.join(base,'contracts.qnt'),module);
    const story=c.evaluateValue('story');
    histories[module]=[{label:'story-rejection-prefix',inputs:story.slice(0,3),mode:'explicit-Quint-story'},
      {label:'story-complete',inputs:story,mode:'explicit-Quint-story'}];
    for(const seed of [1,7,19]){
      const generator=new Contract(path.join(base,'contracts.qnt'),module,seed);
      generator.action('init');const states=[generator.snapshot()];const inputs=[];
      for(let i=0;i<20;i++){
        generator.action('step');
        if(generator.evaluateValue('safe')!==true)throw new Error('Quint generator invariant failed');
        const state=generator.snapshot();states.push(state);inputs.push(state.event);
      }
      histories[module].push({label:`generated-${seed}`,inputs,mode:'Quint-step-action',seed,model_states:states});
    }
    fs.writeFileSync(path.join(out,`${module}-histories.json`),JSON.stringify(histories[module],null,2)+'\n');
  }
  const runs=[];
  const execute=async(options,expected,step,boundary)=>{
    const output=path.join(out,`${options.module}-${options.provider}-${options.label}.json`);
    const result=await validate({...options,output});
    const row={module:options.module,provider:options.provider,label:options.label,status:result.status,
      checked_outer_steps:result.observations.length,checked_dependency_calls:result.dependency_observations.length,
      input_sha256:digest(JSON.stringify(options.inputs)),failure_step:result.failure_step,
      failure_boundary:result.failure_boundary,expected,output};
    runs.push(row);
    if(result.status!==expected||(step!==undefined&&result.failure_step!==step)||(boundary!==undefined&&result.failure_boundary!==boundary)){
      throw new Error(`Unexpected experiment result ${JSON.stringify(row)} ${result.error||''}`);
    }
    console.log(`${row.status}: ${row.module}/${row.provider}/${row.label}`);
  };
  // Identical immutable per-consumer inputs through BOTH provider bindings.
  for(const module of ['store','dml','bank'])for(const provider of ['native','quint'])for(const history of histories[module]){
    await execute({module,provider,label:history.label,inputs:history.inputs},'pass');
  }
  for(const module of ['dml','bank'])for(const provider of ['native','quint']){
    await execute({module,provider,label:'fault-consumer-rejection',inputs:histories[module][0].inputs,
      consumerCommand:[path.join(base,'mutants'),module,'rejection']},'nonconforming',3,'app');
  }
  for(const module of ['store','dml','bank']){
    await execute({module,provider:'native',label:'fault-provider-state',inputs:histories[module][0].inputs,
      providerCommand:[path.join(base,'mutants'),'store','state']},'nonconforming',2,'store');
  }
  await execute({module:'store',provider:'native',label:'fault-provider-result',inputs:histories.store[0].inputs,
    providerCommand:[path.join(base,'mutants'),'store','result']},'nonconforming',1,'store');
  const sources=['contracts.qnt','generate.py','generated/contracts.hpp','generated/metadata.json',
    'evaluator.cjs','model-provider.cjs','json.hpp','components.hpp','native.cpp','mutants.cpp',
    'runtime.cjs','validator.cjs','run-experiment.cjs','run-all.sh','test-evaluator.cjs',
    'test-codec.cpp','fault-endpoint.cjs','test-failclosed.cjs','test-generation.py','compare-evidence.cjs'];
  const hashes=Object.fromEntries(sources.map(file=>[file,hashFile(file)]));
  const summary={quint_version:version,runs,source_sha256:hashes,
    counts:{conforming_composed_runs:runs.filter(r=>r.expected==='pass'&&r.module!=='store').length,
      conforming_store_runs:runs.filter(r=>r.expected==='pass'&&r.module==='store').length,
      detected_negative_controls:runs.filter(r=>r.expected==='nonconforming').length,
      unexpected_failures:0,
      conforming_outer_boundaries:runs.filter(r=>r.expected==='pass').reduce((n,r)=>n+r.checked_outer_steps,0),
      conforming_dependency_boundaries:runs.filter(r=>r.expected==='pass').reduce((n,r)=>n+r.checked_dependency_calls,0)},
    native_binary_sha256:hashFile('native'),mutant_binary_sha256:hashFile('mutants'),
    distinction:'Native provider independently implemented; Quint provider self-consistency is not independent provider evidence.'};
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(summary,null,2)+'\n');
  console.log(JSON.stringify(summary.counts));
}
main().catch(error=>{fs.writeFileSync(path.join(out,'FAILED.json'),JSON.stringify({status:'experiment_failed',error:error.stack},null,2)+'\n');console.error(error.stack);process.exitCode=1;});
