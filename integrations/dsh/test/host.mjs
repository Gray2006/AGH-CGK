// Actual official DSH registry, not a fake Context or ToolRuntime.
import { Context } from '@deepseek-ai/cordis';
import { ToolRuntime } from '@deepseek-ai/dsh-tools';
import { SystemPrompt } from '@deepseek-ai/dsh-system-prompt';
import * as sessionApi from '@deepseek-ai/dsh-session';
const modern = !sessionApi.SessionStore;
const {SessionStore} = modern ? await import('@deepseek-ai/dsh-session-store') : sessionApi;
const modernData = modern ? await import('@deepseek-ai/dsh-session-data-persisted') : null;
import { createUserMessage, createAssistantMessage } from '@deepseek-ai/dsh-llm';
import * as plugin from '../index.js';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, realpathSync, existsSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const version=(name)=>JSON.parse(readFileSync(new URL(`../node_modules/@deepseek-ai/${name}/package.json`,import.meta.url),'utf8')).version;
const actual=version('dsh');
assert.ok(['0.2.1-rc.2','0.4.0-rc.2'].includes(actual));
if(process.env.DSH_EXPECTED_VERSION)assert.equal(actual,process.env.DSH_EXPECTED_VERSION);
for(const pkg of ['dsh-tools','dsh-session','dsh-system-prompt','dsh-llm',...(modern?['dsh-session-store','dsh-session-data-persisted','dsh-session-projection','dsh-tool-registry-native']:[])])assert.equal(version(pkg),actual,`Mixed DSH SDK: ${pkg}`);
const folder=realpathSync(mkdtempSync(join(tmpdir(),'cgk-dsh-host-')));
try {
  async function hostContext(){
  const ctx=new Context();
  if (modern) {
    const {SessionProjectionRegistry}=await import('@deepseek-ai/dsh-session-projection');
    const native=await import('@deepseek-ai/dsh-tool-registry-native');
    ctx.plugin(modernData.PersistedSessionDataService);ctx.plugin(SessionProjectionRegistry);
    ctx.plugin(SessionStore);ctx.plugin(SystemPrompt);ctx.plugin(ToolRuntime);ctx.plugin(native);
  } else {ctx.plugin(SystemPrompt);ctx.plugin(SessionStore);ctx.plugin(ToolRuntime,{mode:'native'});}
  return ctx;
  }
  const ctx=await hostContext();
  ctx.plugin(plugin,{python:process.env.CGK_DSH_PYTHON || 'python',stateDir:folder,observeTurns:true,reviewTool:true});
  for(let i=0;i<200;i++){try{if(ctx.tools?.get('cgk_status'))break;}catch{} await new Promise(r=>setTimeout(r,50));}
  assert.ok(ctx.tools.get('cgk_status')); assert.ok(ctx.tools.get('cgk_review'));
  const rawCall=async(name,args={})=>{
    const signal=new AbortController().signal;
    const r=modern ? (await ctx.tools.execute({calls:[{type:'tool-call',id:'cgk-test-'+name,name,arguments:JSON.stringify(args)}],signal})).results[0].result : await ctx.tools.execute({callId:'cgk-test-'+name,name,arguments:args,signal});
    return r;
  };
  const call=async(name,args={})=>{const r=await rawCall(name,args);assert.equal(r.isError,false,JSON.stringify(r));return JSON.parse(r.value);};
  assert.equal((await rawCall('cgk_status',{unexpected:'x'})).isError,true);
  assert.equal((await rawCall('cgk_review',{user:'x'})).isError,true);
  const status=await call('cgk_status'); assert.equal(status.backend,'actual-python-cgk');
  assert.equal(status.model_calls,0); assert.equal(status.observed_turns,0);
  const review=await call('cgk_review',{user:'构建为什么失败？',draft:'需要注意的是，解析失败。希望这能帮到你！'});
  assert.equal(review.text,'解析失败。'); assert.equal(review.audit_verified,true); assert.equal(review.state_written,false);
  assert.equal((await call('cgk_status')).observed_turns,0);
  // This is a declared synthetic event fixture through the real SessionStore,
  // not a simulated model or Context. The separate headless receipt covers live model output.
  const session=modern ? ctx.sessions.prepare(await ctx.sessionData.create(sessionApi.SessionId('cgk-host-fixture')), {mode:'create'}) : ctx.sessions.create();
  if(modern){ctx.sessions.enter(session);ctx.sessions.announce(session);}
  function emitFixture(turn,reason){
    session.append('turn/start',{turn});
    session.append('user/message',createUserMessage({content:[{type:'text',text:'以后回答请尽量简短。'}],source:{kind:'user'}}),{surfaceOp:'append'});
    session.append('step/start',{turn,step:1});
    const message=createAssistantMessage({content:[{type:'text',text:'好的。'}],source:{kind:'model',provider:'fixture-only',model:'fixture-only'}});
    session.append('assistant/message',{turn,step:1,message,stream:[]},{surfaceOp:'append'});
    session.append('step/end',{turn,step:1}); session.append('turn/end',{turn,reason:{kind:reason}});
  }
  emitFixture(1,'max-tokens'); assert.equal((await call('cgk_status')).observed_turns,0);
  emitFixture(2,'completed'); const learned=await call('cgk_status');
  assert.equal(learned.observed_turns,1); assert.ok(learned.guidance.includes('一两句'));
  const off=await hostContext(); const offPath=join(folder,'restricted');
  off.plugin(plugin,{python:process.env.CGK_DSH_PYTHON || 'python',stateDir:offPath,statusTool:false,observeTurns:false,reviewTool:false});
  // Wait for plugin setup; the restricted profile registers neither CGK tool.
  await new Promise(r=>setTimeout(r,1500));
  assert.equal(off.tools.get('cgk_status'),undefined);assert.equal(off.tools.get('cgk_review'),undefined);assert.equal(existsSync(offPath),false);
  const noticeDir=join(folder,'manual-notices');
  for(let n=0;n<2;n++){
    const privateHost=await hostContext();
    privateHost.plugin(plugin,{python:process.env.CGK_DSH_PYTHON || 'python',stateDir:join(folder,'no-learning'),onboardingDir:noticeDir});
    for(let i=0;i<200;i++){try{if(privateHost.tools?.get('cgk_status'))break;}catch{} await new Promise(r=>setTimeout(r,50));}
    assert.ok(privateHost.tools.get('cgk_status'));
    assert.ok(existsSync(join(noticeDir,'cgk-onboarding.sqlite')));assert.equal(existsSync(join(folder,'no-learning')),false);
  }
  console.log('PASS actual DSH ToolRuntime dispatch -> Python AGH-CGK -> signed in-process audit. No simulated Context.');
} finally {rmSync(folder,{recursive:true,force:true});}
