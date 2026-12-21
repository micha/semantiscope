'use strict';
// One validator, independent of component domains and provider implementation.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {Contract,version} = require('./evaluator.cjs');
const {ModelProvider} = require('./model-provider.cjs');
const {NativeEndpoint,Runtime,clone} = require('./runtime.cjs');
const base=__dirname;
class Violation extends Error {
  constructor(boundary){super('Quint contract rejected actual boundary');this.boundary=boundary;}
}
function boolVerdict(contract,name,args) {
  const value=contract.call(name,args);
  if(typeof value!=='boolean') throw new Error('Quint verdict must be Boolean');
  return value;
}
async function validate(options) {
  const file=path.join(base,'contracts.qnt');
  let metadata;
  const report={module:options.module,provider:options.provider,label:options.label,status:'infrastructure_error',
    requested_steps:options.inputs.length,quint_version:version,observations:[],dependency_observations:[],bindings:[],
    input_history:clone(options.inputs)};
  let runtime;
  const endpoints=[];
  try {
    metadata=JSON.parse(fs.readFileSync(path.join(base,'generated/metadata.json'),'utf8'));
    report.contract_sha256=crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
    const rootContract=new Contract(file,options.module);
    const initial=rootContract.evaluateValue('initial');
    const description=metadata.modules[options.module];
    if(!description)throw new Error('Missing generated module metadata');
    const components={};const bindings={};const contracts={};
    // Convention: OwnState denotes the local root record; State's other named
    // module::State members denote required provider instances. Names and types
    // are read from generated declarations, never application-specific maps.
    const fields=description.components;
    const composed=Array.isArray(fields)&&fields.length>0;
    const ownFields=composed?fields.filter(f=>f.type==='OwnState'&&f.module===options.module):[];
    if(composed&&ownFields.length!==1)throw new Error('Aggregate State must declare exactly one local OwnState');
    const root=composed?ownFields[0].name:options.module;
    if(!root)throw new Error('Aggregate State must declare one local OwnState');
    const makeNative=async (module,state,command)=>{
      const endpoint=new NativeEndpoint(command||[path.join(base,'native'),module],module);
      endpoints.push(endpoint);
      components[module===options.module?root:module]=endpoint;
      await endpoint.initialize(state,metadata.schema_id);
      return endpoint;
    };
    if(composed) {
      await makeNative(options.module,initial[root],options.consumerCommand);
      for(const field of fields.filter(f=>f.name!==root)) {
        if(field.type!=='State')throw new Error('Dependency field must reference module::State');
        const contract=new Contract(file,field.module);contracts[field.name]=contract;
        let provider;
        if(options.provider==='native') {
          provider=new NativeEndpoint(options.providerCommand||[path.join(base,'native'),field.module],field.module);
          endpoints.push(provider);
          components[field.name]=provider;
          await provider.initialize(initial[field.name],metadata.schema_id);
        }else if(options.provider==='quint') {
          provider=new ModelProvider(new Contract(file,field.module),initial[field.name]);
          provider.identity={kind:'executable-quint',module:field.module,file,quint_version:version};
          components[field.name]=provider;
        }else throw new Error('Unknown provider binding');
        if(bindings[root])throw new Error('This bounded protocol supports one dependency per caller');
        bindings[root]=field.name;
      }
    }else {
      contracts[root]=rootContract;
      if(options.provider==='native') await makeNative(options.module,initial,options.providerCommand);
      else if(options.provider==='quint') {
        components[root]=new ModelProvider(new Contract(file,options.module),initial);
        components[root].identity={kind:'executable-quint',module:options.module,file,quint_version:version};
      }else throw new Error('Unknown provider binding');
    }
    runtime=new Runtime(components,bindings,async boundary=>{
      if(boundary.instance===root)return;
      const contract=contracts[boundary.instance];
      if(!contract)throw new Error('No contract for actual dependency binding');
      const accepted=boolVerdict(contract,'accepts',[boundary.before,boundary.input,boundary.result,boundary.after]);
      const observation={...boundary,accepted};report.dependency_observations.push(observation);
      if(!accepted) {
        observation.permitted=contract.call('transition',[boundary.before,boundary.input]);
        throw new Violation(observation);
      }
    });
    report.bindings=Object.entries(components).map(([instance,c])=>({instance,...c.identity,
      contract_sha256:report.contract_sha256,depends_on:bindings[instance]||null}));
    const snapshot=async()=>composed?runtime.snapshot():components[root].snapshot();
    report.initial_observed=await snapshot();
    // Encoding validates complete declared state; Quint itself judges equality.
    if(!boolVerdict(rootContract,'initialAccepts',[report.initial_observed])) {
      report.status='nonconforming';report.failure_step=0;report.failure_boundary='initial';return report;
    }
    for(let step=1;step<=options.inputs.length;step++) {
      report.current_step=step;
      const input=options.inputs[step-1];
      rootContract.encode(input,rootContract.typeOf('Input'));
      const before=await snapshot();
      let result;
      try {result=await runtime.call(root,input);}
      catch(error) {
        if(error instanceof Violation){report.status='nonconforming';report.failure_step=step;report.failure_boundary=error.boundary.instance;report.first_rejected_boundary=error.boundary;return report;}
        throw error;
      }
      const after=await snapshot();
      const accepted=boolVerdict(rootContract,'accepts',[before,input,result,after]);
      const observation={step,input:clone(input),before,result:clone(result),after,accepted};
      report.observations.push(observation);
      if(!accepted){
        observation.permitted=rootContract.call('transition',[before,input]);
        report.status='nonconforming';report.failure_step=step;report.failure_boundary=root;
        return report; // No later request can conceal a rejected boundary defect.
      }
    }
    report.status='pass';return report;
  }catch(error) {
    report.status='infrastructure_error';report.error=error.stack||String(error);return report;
  }finally {
    if(runtime) runtime.close();
    else for(const endpoint of endpoints)endpoint.close();
    if(options.output)fs.writeFileSync(path.resolve(options.output),JSON.stringify(report,null,2)+'\n');
  }
}
module.exports={validate};
