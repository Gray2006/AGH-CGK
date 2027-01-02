// Native official DSH ToolRuntime fixture for optional private next word bridge.
import { Context } from '@deepseek-ai/cordis';
import { ToolRuntime } from '@deepseek-ai/dsh-tools';
import { SystemPrompt } from '@deepseek-ai/dsh-system-prompt';
import * as sessionApi from '@deepseek-ai/dsh-session';
const modern=!sessionApi.SessionStore;
const {SessionStore}=modern?await import('@deepseek-ai/dsh-session-store'):sessionApi;
const data=modern?await import('@deepseek-ai/dsh-session-data-persisted'):null;
import * as plugin from '../next-word.js';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync,rmSync,realpathSync,readFileSync } from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import assert from 'node:assert/strict';
const folder=realpathSync(mkdtempSync(join(tmpdir(),'cgk-next-word-')));
const py=process.env.CGK_DSH_PYTHON;
const db=join(folder,'private.sqlite');
try{
  const seed=spawnSync(py,['-c',`
from pathlib import Path
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.lexicon import Sense
from agh_cgk.runtime.capacity import Capacity
import sys
k=CognitiveKernel(Path(sys.argv[1]),principal="fixture",scope="private",total_tokens=1000,foreground_tokens=0,
slots=2,capacity=Capacity(memory_bytes=100),protected=Capacity(),
module_demands={n:Capacity(memory_bytes=10) for n in ("lexicon","affect","world","planner","experience")})
k.record_word(Sense("e","private","fixture","纸鹤","meaning","先检查笔记",("学习",),"confirm",1,1,True),authorized=True)
`,db],{encoding:'utf8'});
  assert.equal(seed.status,0,seed.stderr);
  const sha=()=>createHash('sha256').update(readFileSync(db)).digest('hex');
  const before=sha();
  async function host(){
    const ctx=new Context();
    if(modern){
      const {SessionProjectionRegistry}=await import('@deepseek-ai/dsh-session-projection');
      const native=await import('@deepseek-ai/dsh-tool-registry-native');
      ctx.plugin(data.PersistedSessionDataService);ctx.plugin(SessionProjectionRegistry);
      ctx.plugin(SessionStore);ctx.plugin(SystemPrompt);ctx.plugin(ToolRuntime);ctx.plugin(native);
    }else{ctx.plugin(SystemPrompt);ctx.plugin(SessionStore);ctx.plugin(ToolRuntime,{mode:'native'});}
    return ctx;
  }
  const config={python:py,dbPath:db,principal:'fixture',scope:'private',
    allowedTerms:['纸鹤','雾窗'],enabled:true,privateProfile:true,ownerConsent:true};
  const ctx=await host();ctx.plugin(plugin,config);
  async function ready(c){
    for(let i=0;i<160;i++){try{if(c.tools?.get('cgk_next_word'))return;}catch{}await new Promise(r=>setTimeout(r,50));}
    throw Error('CGK tool not registered');
  }
  await ready(ctx);
  async function raw(c,args){
    const signal=new AbortController().signal;
    return modern?(await c.tools.execute({calls:[{type:'tool-call',id:'next-word-test',name:'cgk_next_word',arguments:JSON.stringify(args)}],signal})).results[0].result:
      await c.tools.execute({callId:'next-word-test',name:'cgk_next_word',arguments:args,signal});
  }
  const a=await raw(ctx,{term:'纸鹤',contexts:['学习']});
  assert.equal(a.isError,false,JSON.stringify(a));
  const result=JSON.parse(a.value);
  assert.equal(result.state,'resolved');assert.ok(result.text.includes('先检查笔记'));assert.equal(result.model_calls,0);
  const unknown=JSON.parse((await raw(ctx,{term:'雾窗',contexts:[]})).value);
  assert.equal(unknown.state,'unknown');
  assert.equal((await raw(ctx,{term:'未授权',contexts:[]})).isError,true);
  const other=await host();other.plugin(plugin,{...config,scope:'shared'});await ready(other);
  assert.equal((await raw(other,{term:'纸鹤',contexts:['学习']})).isError,true);
  const bound=await host();bound.plugin(plugin,{...config,bindCurrentContext:true,
    contextTerms:[{term:'纸鹤',tags:['学习']}]});await ready(bound);
  // No authenticated Agent/session/current direct turn in this native caller.
  assert.equal((await raw(bound,{term:'纸鹤',contexts:['学习']})).isError,true);
  const off=await host();off.plugin(plugin,{...config,privateProfile:false});
  await new Promise(r=>setTimeout(r,1000));
  assert.equal(off.tools.get('cgk_next_word'),undefined);
  assert.equal(sha(),before);
  console.log('PASS native DSH next-word lookup, exact owner/allowlist, no model, original DB SHA unchanged');
}finally{rmSync(folder,{recursive:true,force:true});}
