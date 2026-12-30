// Actual official DSH 0.2.1-rc.2 registry, not a fake Context or ToolRuntime.
import { Context } from '@deepseek-ai/cordis';
import { ToolRuntime } from '@deepseek-ai/dsh-tools';
import { SystemPrompt } from '@deepseek-ai/dsh-system-prompt';
import { SessionStore } from '@deepseek-ai/dsh-session';
import { createUserMessage, createAssistantMessage } from '@deepseek-ai/dsh-llm';
import * as plugin from '../index.js';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, realpathSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const folder=realpathSync(mkdtempSync(join(tmpdir(),'cgk-dsh-host-')));
try {
  const ctx=new Context();
  ctx.plugin(SystemPrompt);ctx.plugin(SessionStore);ctx.plugin(ToolRuntime,{mode:'native'});
  ctx.plugin(plugin,{python:process.env.CGK_DSH_PYTHON || 'python',stateDir:folder,observeTurns:true,reviewTool:true});
  for(let i=0;i<200&&!ctx.tools?.get('cgk_status');i++) await new Promise(r=>setTimeout(r,50));
  assert.ok(ctx.tools.get('cgk_status')); assert.ok(ctx.tools.get('cgk_review'));
  const call=async(name,args={})=>{
    const r=await ctx.tools.execute({callId:'cgk-test-'+name,name,arguments:args,signal:new AbortController().signal});
    assert.equal(r.isError,false,JSON.stringify(r)); return JSON.parse(r.value);
  };
  const status=await call('cgk_status'); assert.equal(status.backend,'actual-python-cgk');
  assert.equal(status.model_calls,0); assert.equal(status.observed_turns,0);
  const review=await call('cgk_review',{user:'构建为什么失败？',draft:'需要注意的是，解析失败。希望这能帮到你！'});
  assert.equal(review.text,'解析失败。'); assert.equal(review.audit_verified,true); assert.equal(review.state_written,false);
  assert.equal((await call('cgk_status')).observed_turns,0);
  // This is a declared synthetic event fixture through the real SessionStore,
  // not a simulated model or Context. The separate headless receipt covers live model output.
  const session=ctx.sessions.create();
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
  console.log('PASS actual DSH ToolRuntime dispatch -> Python AGH-CGK -> signed in-process audit. No simulated Context.');
} finally {rmSync(folder,{recursive:true,force:true});}
