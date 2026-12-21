'use strict';
// Protocol fault injection only; never a provider in positive conformance runs.
const readline=require('node:readline');
const metadata=require('./generated/metadata.json');
const mode=process.argv[2],moduleName=process.argv[3];
let state;
readline.createInterface({input:process.stdin}).on('line',line=>{
  const message=JSON.parse(line);
  if(message.tag==='Init'){
    state=message.value;
    console.log(JSON.stringify({tag:'Ready',value:{contract:moduleName,schema_id:mode==='schema'?'stale-schema':metadata.schema_id}}));
  }else if(message.tag==='Observe')console.log(JSON.stringify({tag:'State',value:state}));
  else if(message.tag==='Call')process.stdout.write('{invalid-json\n');
  else process.exit(2);
});
