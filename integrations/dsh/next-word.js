// Independent opt-in private tool. Stable index.js behavior is untouched.
import { spawn } from 'node:child_process';
import { isAbsolute } from 'node:path';

export const name='agh-cgk-next-word';
export const inject=['tools'];
const protocol='agh-cgk.dsh-next-word/1';
const out={schema:{type:'string'},render:(_a,v)=>[{type:'text',text:v}]};
function invoke(config,input,signal){
  return new Promise((resolve,reject)=>{
    if(signal?.aborted)return reject(new Error('CGK lookup cancelled'));
    const env={};
    for(const k of ['PATH','Path','SYSTEMROOT','SystemRoot','WINDIR','HOME','USERPROFILE','TMP','TEMP','TMPDIR','PYTHONPATH','LANG','LC_ALL']){
      if(process.env[k]!==undefined)env[k]=process.env[k];
    }
    env.PYTHONUTF8='1';
    const args=['-m','agh_cgk.cognitive.host_word','--db='+config.dbPath,'--principal='+config.principal,
      '--scope='+config.scope,'--owner-consent',...config.allowedTerms.map(x=>'--allow='+x)];
    const child=spawn(config.python,args,{stdio:['pipe','pipe','pipe'],shell:false,windowsHide:true,env});
    let size=0,stopped=false;const chunks=[];
    const stop=()=>{stopped=true;child.kill();};
    const timer=setTimeout(stop,15000);
    signal?.addEventListener('abort',stop,{once:true});
    child.stdin.on('error',()=>{});
    child.stderr.on('data',()=>{});
    child.stdout.on('data',x=>{size+=x.length;if(size>16384)stop();else chunks.push(x);});
    child.on('error',()=>{stopped=true;});
    child.on('close',code=>{
      clearTimeout(timer);signal?.removeEventListener('abort',stop);
      if(stopped||code!==0)return reject(new Error('Private CGK lookup unavailable'));
      try{
        const value=JSON.parse(Buffer.concat(chunks).toString('utf8'));
        if(value.ok!==true||value.protocol!==protocol||value.model_calls!==0||value.state_written!==false)throw Error();
        resolve(value);
      }catch{return reject(new Error('Invalid CGK response'));}
    });
    child.stdin.end(JSON.stringify({protocol,term:input.term,contexts:input.contexts}));
  });
}
// A narrow host-side repair for a model omitting a context explicitly present
// in the authenticated direct turn. Never infer tags or read older history.
export function directRecallContexts(query,term,tags){
  if(typeof query!=='string'||query.length>2000||typeof term!=='string'||!Array.isArray(tags))return null;
  if(/翻译|引用|示例|代码|别查|不要查|无需查|不想.{0,3}查|不需要.{0,3}查|假设|模拟/.test(query))return null;
  if(!/什么意思|指什么|含义|还记得|记得吗/.test(query))return null;
  const quoted=[`“${term}”`,`「${term}」`,`"${term}"`,`'${term}'`];
  if(!quoted.some(x=>query.includes(x)))return null;
  let outside=query;
  for(const q of quoted)outside=outside.split(q).join('');
  if(tags.some(x=>['不是','不在','并非','非'].some(prefix=>outside.includes(prefix+x))))return null;
  return tags.filter(x=>outside.includes(x));
}
export function uniqueDirectRecall(query,tagMap){
  const matches=[];
  for(const [term,tags] of tagMap){
    const contexts=directRecallContexts(query,term,tags);
    if(contexts!==null)matches.push({term,contexts});
  }
  return matches.length===1?matches[0]:null;
}
function directText(message){
  if(!Array.isArray(message?.content)||!message.content.length||message.content.some(x=>x.type!=='text'||typeof x.text!=='string'))return null;
  const text=message.content.map(x=>x.text).join('\n').trim();
  return text&&text.length<=2000?text:null;
}
export async function apply(ctx,raw={}){
  // No registration, disk access, or subprocess without all three explicit owner flags.
  if(raw.enabled!==true||raw.privateProfile!==true||raw.ownerConsent!==true)return;
  if(!isAbsolute(raw.python||'')||!isAbsolute(raw.dbPath||'')||
    typeof raw.principal!=='string'||!raw.principal||typeof raw.scope!=='string'||!raw.scope||
    !Array.isArray(raw.allowedTerms)||!raw.allowedTerms.length||raw.allowedTerms.length>64||
    raw.allowedTerms.some(x=>typeof x!=='string'||!x||x.length>256))throw new Error('CGK private configuration invalid');
  const config={python:raw.python,dbPath:raw.dbPath,principal:raw.principal,scope:raw.scope,allowedTerms:[...raw.allowedTerms]};
  const bound=raw.bindCurrentContext===true;
  const tagMap=new Map();
  const turns=new Map();
  if(bound){
    if(!Array.isArray(raw.contextTerms)||!raw.contextTerms.length||raw.contextTerms.length>64)
      throw new Error('Explicit private term-context map required');
    for(const item of raw.contextTerms){
      if(!item||!config.allowedTerms.includes(item.term)||tagMap.has(item.term)||
         !Array.isArray(item.tags)||item.tags.length>16||new Set(item.tags).size!==item.tags.length||
         item.tags.some(x=>typeof x!=='string'||!x||x.length>256))throw new Error('Invalid private context map');
      tagMap.set(item.term,[...item.tags]);
    }
    ctx.on('session/event',(session,event)=>{
      if(!session||typeof session!=='object'||session.header?.meta?.origin==='subagent')return;
      const sid=typeof session.id==='string'?session.id:null;
      if(!sid||sid.length>256)return;
      if(event.type==='turn/start'){
        if(!turns.has(sid)&&turns.size>=64)return;
        turns.set(sid,{turn:event.data.turn,user:null,blocked:false});
      }else{
        const current=turns.get(sid);
        if(!current)return;
        if(event.type==='user/message'){
          // Official DSH appends its own runtime-context message after the
          // direct user message. Ignore that context entirely, not as input.
          if(event.data.source?.kind==='runtime-context')return;
          if(event.data.source?.kind!=='user'||current.user!==null){
            current.blocked=true;
          }else{
            current.user=directText(event.data);
            if(current.user===null)current.blocked=true;
          }
        }else if(event.type==='turn/end'){
          turns.delete(sid);
        }
      }
    });
  }
  ctx.tools.register({
    name:'cgk_next_word',
    description:'本人明确问以前说过的私人词语是什么意思、指什么或是否还记得时，用此工具查询，不要猜测。只查当前问题中的词和场景，只读、不学习。答复时直接解释含义。 English: recall explicitly requested personal vocabulary only.',
    parameters:{type:'object',properties:{term:{type:'string',maxLength:256,description:'用户明确询问的原词'},
      contexts:{type:'array',items:{type:'string',maxLength:256},maxItems:16,description:'用户提到的场景词，如学习；没有则为空数组'}},required:['term','contexts'],additionalProperties:false},
    output:out,
    async execute(input,exec){
      if(!input||Object.keys(input).length!==2||typeof input.term!=='string'||!Array.isArray(input.contexts)
        ||input.contexts.some(x=>typeof x!=='string'))throw new Error('Invalid private word request');
      let verifiedInput=input;
      if(bound){
        const session=exec.agent?.session;
        const sid=typeof session?.id==='string'?session.id:null;
        const current=sid&&turns.get(sid);
        if(!session||session.header?.meta?.origin==='subagent'||!current||current.blocked||!current.user)
          throw new Error('No authorized direct recall turn');
        const direct=uniqueDirectRecall(current.user,tagMap);
        if(direct===null)throw new Error('No unique owner-approved quoted term explicitly requested');
        // The direct user turn alone authorizes the exact term and tags.
        // Even an erroneous model argument cannot broaden or redirect access.
        verifiedInput=direct;
      }
      const value=await invoke(config,verifiedInput,exec.signal);
      if(bound){
        if(value.term!==verifiedInput.term||!(value.meaning===null||typeof value.meaning==='string'))
          throw new Error('CGK response does not bind the verified requested term');
        if(input.term!==verifiedInput.term){
          // Explicitly disambiguate a corrected model argument for its next
          // generation. Do not invent or change the stored meaning.
          return JSON.stringify({...value,argument_corrected:true,
            note:'实际查询词为 term 字段中的词。请不要把原工具参数当作用户询问对象。'});
        }
      }
      return JSON.stringify(value);
    },
  });
}
