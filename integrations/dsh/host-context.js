// Explicit host-only preflight, NOT a DSH tool or automatic plugin.
// Do not attach this to a global systemPrompt hook; bind the real private
// authenticated session and current verified episode in the host instead.
import {spawn} from 'node:child_process';
import {isAbsolute} from 'node:path';

const protocol='agh-cgk.dsh-next-context/1';
const permittedSuffixes=new Set(['','只回应感受，不给方案。','给简短具体建议。','分享对方的喜悦。','围绕当前事实交流。']);
const bounded=x=>typeof x==='string'&&x.length>0&&x.length<=256&&x.trim()===x;
function skip(){return {suffix:'',model_calls:0,state_written:false,backend:'host-preflight-skip'};}

export function createContextPreflight(raw={}){
  if(raw.enabled!==true||raw.privateProfile!==true||raw.ownerConsent!==true)return async()=>skip();
  if(!isAbsolute(raw.python||'')||!isAbsolute(raw.dbPath||'')||!bounded(raw.principal)||!bounded(raw.scope)
    ||!bounded(raw.privateSessionId)||!Number.isSafeInteger(raw.maxAgeMs)||raw.maxAgeMs<0||raw.maxAgeMs>7*86400000
    ||!Array.isArray(raw.allowedEpisodes)||raw.allowedEpisodes.length===0||raw.allowedEpisodes.length>64
    ||raw.allowedEpisodes.some(pair=>!Array.isArray(pair)||pair.length!==2||!pair.every(bounded)))
    throw Error('CGK private host context configuration invalid');
  const config={python:raw.python,dbPath:raw.dbPath,principal:raw.principal,scope:raw.scope,
    sessionId:raw.privateSessionId,maxAgeMs:raw.maxAgeMs,allowedEpisodes:raw.allowedEpisodes.map(a=>[...a])};
  return async(verifiedTurn,signal)=>{
    // Never use model-supplied arguments or infer a source from message text.
    if(!verifiedTurn||verifiedTurn.sessionId!==config.sessionId||verifiedTurn.sourceKind!=='direct-user'
       ||verifiedTurn.mode!=='reply'||verifiedTurn.hiddenContextNeeded!==true)return skip();
    if(!config.allowedEpisodes.some(([c,e])=>c===verifiedTurn.context&&e===verifiedTurn.episode))return skip();
    if(signal?.aborted)throw Error('Private CGK preflight cancelled');
    return new Promise((resolve,reject)=>{
      const env={};
      for(const k of ['PATH','Path','SYSTEMROOT','SystemRoot','WINDIR','HOME','USERPROFILE','TMP','TEMP','TMPDIR','PYTHONPATH','LANG','LC_ALL'])
        if(process.env[k]!==undefined)env[k]=process.env[k];
      env.PYTHONUTF8='1';
      const args=['-m','agh_cgk.cognitive.host_context','--db='+config.dbPath,'--principal='+config.principal,
        '--scope='+config.scope,'--max-age-ms='+config.maxAgeMs,'--owner-consent',
        ...config.allowedEpisodes.map(x=>'--episode='+JSON.stringify(x))];
      const child=spawn(config.python,args,{stdio:['pipe','pipe','pipe'],shell:false,windowsHide:true,env});
      let stopped=false,size=0;const chunks=[];
      const stop=()=>{stopped=true;child.kill();};
      const timer=setTimeout(stop,5000);
      signal?.addEventListener('abort',stop,{once:true});
      child.stdin.on('error',()=>{});
      child.stderr.on('data',()=>{});
      child.stdout.on('data',x=>{size+=x.length;if(size>4096)stop();else chunks.push(x);});
      child.on('error',()=>{stopped=true;});
      child.on('close',code=>{
        clearTimeout(timer);signal?.removeEventListener('abort',stop);
        if(stopped||code!==0)return reject(Error('Private CGK preflight unavailable'));
        try{
          const value=JSON.parse(Buffer.concat(chunks).toString('utf8'));
          if(value.ok!==true||value.protocol!==protocol||value.backend!=='actual-python-cgk-next'
             ||value.model_calls!==0||value.state_written!==false||!permittedSuffixes.has(value.suffix))throw Error();
          resolve({suffix:value.suffix,model_calls:0,state_written:false,backend:value.backend});
        }catch{return reject(Error('Invalid CGK preflight response'));}
      });
      child.stdin.end(JSON.stringify({protocol,context:verifiedTurn.context,episode:verifiedTurn.episode,
        source_kind:'direct-user',mode:'reply',hidden_context_needed:true}));
    });
  };
}
