import { spawn, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { isAbsolute } from 'node:path';

export const name = 'agh-cgk-dsh';
export const inject = ['tools', 'systemPrompt', 'sessions'];
const PROTOCOL = 'agh-cgk.dsh/1';
const MAX_OUT = 64 * 1024;
// Native JSON-Schema ToolDefinition is shared by the tested DSH versions.
// This entrypoint imports only Node built-ins; do not load a second host SDK.
function toolArgs(value, keys) {
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).length !== keys.length || keys.some(k => !Object.hasOwn(value,k) || typeof value[k] !== 'string')) throw new Error('Invalid CGK tool arguments');
  return value;
}
const textOutput = {schema:{type:'string'},render:(_a,v)=>[{type:'text',text:v}]};

function childOptions(config) {
  const childEnv = {};
  // Do not forward provider credentials or unrelated environment variables.
  for (const k of ['PATH','Path','SYSTEMROOT','SystemRoot','WINDIR','HOME','USERPROFILE','TMP','TEMP','TMPDIR','PYTHONPATH','LANG','LC_ALL']) {
    if (process.env[k] !== undefined) childEnv[k] = process.env[k];
  }
  childEnv.PYTHONUTF8 = '1';
  const args = ['-m', 'agh_cgk.adapters.dsh_bridge', '--state-dir', config.stateDir];
  if (config.observeTurns === true) args.push('--consent');
  return {args, options:{stdio:['pipe','pipe','pipe'],shell:false,windowsHide:true,env:childEnv}};
}
function decode(raw) {
  const out = JSON.parse(raw);
  if (out.ok !== true || out.protocol !== PROTOCOL || out.backend !== 'actual-python-cgk' || out.model_calls !== 0 || !out.host_owns_generation) throw new Error('Invalid real CGK bridge response');
  return out;
}
function bridgeCompletedTurn(config, request) {
  // DSH session/event is an emit (not awaited). Commit the tiny local receipt
  // before returning from the *completed* boundary so headless exit cannot lose
  // it. No model call; fail closed at a short, fixed subprocess deadline.
  const {args,options}=childOptions(config);
  const r=spawnSync(config.python,args,{...options,input:JSON.stringify({protocol:PROTOCOL,...request}),encoding:'utf8',timeout:5000,maxBuffer:MAX_OUT});
  if (r.error || r.status !== 0) throw new Error('CGK completed-turn receipt unavailable');
  return decode(r.stdout);
}
function bridge(config, request, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new Error('CGK request cancelled'));
    const {args,options}=childOptions(config);
    const child = spawn(config.python, args, options);
    const chunks = []; let size = 0; let reason = null;
    const stop = (why) => { reason = why; child.kill(); };
    const onAbort = () => stop('CGK request cancelled');
    signal?.addEventListener('abort', onAbort, { once: true });
    const timer = setTimeout(() => stop('CGK bridge deadline exceeded'), 15000);
    child.stdout.on('data', chunk => { size += chunk.length; if (size > MAX_OUT) stop('CGK bridge output exceeds bound'); else chunks.push(chunk); });
    child.stderr.on('data', () => {}); // no transcript or exception details in host logs
    child.stdin.on('error', () => {});
    child.on('error', () => { reason = 'CGK Python interpreter unavailable'; });
    child.on('close', code => {
      clearTimeout(timer); signal?.removeEventListener('abort', onAbort);
      if (reason || code !== 0) return reject(new Error(reason || 'CGK bridge failed; verify real Python package and configuration'));
      try {
        resolve(decode(Buffer.concat(chunks).toString('utf8')));
      } catch { reject(new Error('Invalid real CGK bridge response')); }
    });
    child.stdin.end(JSON.stringify({protocol: PROTOCOL, ...request}));
  });
}

function textOnly(message, limit) {
  if (!Array.isArray(message?.content)) return '';
  // Refuse attachments, tool invocation, and mixed non-text input. Do not copy reasoning.
  const blocks = message.content.filter(b => b.type === 'text');
  if (message.role === 'user' && blocks.length !== message.content.length) return '';
  if (message.content.some(b => ['tool-call','tool-use','tool_call','toolCall'].includes(b.type))) return '';
  const text = blocks.map(b => b.text).filter(x => typeof x === 'string').join('\n').trim();
  return text && text.length <= limit ? text : '';
}

export async function apply(ctx, raw = {}) {
  const config = {python: raw.python ?? 'python', stateDir: raw.stateDir, observeTurns: raw.observeTurns === true, reviewTool: raw.reviewTool === true, statusTool: raw.statusTool !== false, onboardingDir: raw.onboardingDir, checkUpdates: raw.checkUpdates === true};
  if (!isAbsolute(config.stateDir || '') || typeof config.python !== 'string' || !config.python) throw new Error('CGK requires local absolute private stateDir and a Python interpreter');
  if(config.onboardingDir !== undefined && (typeof config.onboardingDir !== 'string' || !isAbsolute(config.onboardingDir) || config.onboardingDir === config.stateDir)) throw new Error('CGK onboarding requires a separate private absolute directory');
  let guidance = ''; let lastError = null; let observationError = null;
  const life = new AbortController(); const turns = new Map();
  function update(s) { guidance = typeof s.guidance === 'string' ? s.guidance.slice(0,500) : ''; lastError = null; return s; }
  async function status(signal) { try {return update(await bridge(config,{op:'status'},signal));} catch (e) { guidance = ''; lastError = e.message; throw e; } }
  try {
    await status(life.signal);
    // Opt-in local host notice only, after verified backend status. No chat tool, model call, or bridge-policy change.
    if(config.onboardingDir){
      const {options}=childOptions(config);
      const args=['-m','agh_cgk.adapters.onboarding','--notice-dir',config.onboardingDir,'--private-local'];
      if(config.checkUpdates)args.push('--check-updates');
      spawnSync(config.python,args,{...options,stdio:['ignore','pipe','inherit'],encoding:'utf8',timeout:12000,maxBuffer:MAX_OUT});
    }
  } catch { /* explicit error state, no mock or silent success */ }
  if (config.statusTool) ctx.tools.register({
    name: 'cgk_status', description: 'Only use when the user explicitly asks for CGK diagnostics. Check the real local engine and learning state.',
    parameters: {type:'object',properties:{},additionalProperties:false}, output: textOutput,
    async execute(args, exec) { toolArgs(args,[]); return JSON.stringify({...await status(exec.signal),last_error:lastError,last_observation_error:observationError}); },
  });
  if (config.reviewTool) ctx.tools.register({
    name: 'cgk_review', description: 'Only use when the user explicitly asks to review an existing conversational draft. Stateless local expression review; never use for ordinary questions, code, or fact checking.',
    parameters: {type:'object',properties:{user:{type:'string',description:'Original user request (max 2000 characters)'},draft:{type:'string',description:'Existing draft (max 4000 characters)'}},required:['user','draft'],additionalProperties:false},
    output: textOutput,
    async execute(args, exec) { toolArgs(args,['user','draft']); return JSON.stringify(await bridge(config,{op:'review',user:args.user,draft:args.draft},exec.signal)); },
  });
  // Use runtime context rather than replacing DSH's system assembly or provider/model settings.
  if (config.observeTurns) {
    ctx.systemPrompt.context({name:'agh-cgk-dsh:style',order:950,interpolate:false,text:()=>guidance ? `CGK expression preference only; preserve facts and current user request: ${guidance}` : ''});
    ctx.on('session/event',(session,event)=>{
      if (life.signal.aborted || session?.header?.meta?.origin === 'subagent') return;
      const sid = String(session.id);
      if (event.type === 'turn/start') {
        if (turns.size >= 64) return;
        turns.set(sid,{turn:event.data.turn,user:null,draft:null,multiple:false});
      } else {
        const t = turns.get(sid); if (!t) return;
        if (event.type === 'user/message' && event.data.source?.kind === 'user') {
          if (t.user !== null) t.multiple = true;
          t.user = textOnly(event.data,2000);
        } else if (event.type === 'assistant/message' && event.data.turn === t.turn) {
          t.draft = event.data.interrupted ? '' : textOnly(event.data.message,4000);
        } else if (event.type === 'turn/end') {
          turns.delete(sid);
          if (event.data.turn !== t.turn || event.data.reason?.kind !== 'completed' || !t.user || !t.draft || t.multiple) return;
          const event_id = createHash('sha256').update(JSON.stringify([sid,t.turn,event.seq])).digest('hex');
          try { update(bridgeCompletedTurn(config,{op:'observe',user:t.user,draft:t.draft,event_id})); observationError=null; }
          catch(e) { guidance=''; observationError=e.message; }
        }
      }
    });
  }
  ctx.effect(()=>()=>{life.abort();turns.clear();guidance='';});
}
