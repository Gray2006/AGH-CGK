import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdtempSync,rmSync,realpathSync,readFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createContextPreflight} from '../host-context.js';

const folder=realpathSync(mkdtempSync(join(tmpdir(),'cgk-host-context-')));
const py=process.env.CGK_DSH_PYTHON;
const db=join(folder,'private.sqlite');
try {
  const seed=spawnSync(py,['-c',`
from pathlib import Path
from time import time_ns
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.affect_memory import AffectObservation,AffectTransition
from agh_cgk.runtime.capacity import Capacity
import sys
k=CognitiveKernel(Path(sys.argv[1]),principal="fixture",scope="private",total_tokens=1000,foreground_tokens=0,
slots=2,capacity=Capacity(memory_bytes=100),protected=Capacity(),
module_demands={n:Capacity(memory_bytes=10) for n in ("lexicon","affect","world","planner","experience")})
t=time_ns()//1000000
a=AffectObservation("a","private","fixture","person","report",t-10,t-10,(("anxiety",5000),),"listen",True)
b=AffectObservation("b","private","fixture","person","changed",t,t,(("hope",5000),),"advice",True)
k.record_affect_transition(AffectTransition(a,"work","proposal"),authorized=True)
k.record_affect_transition(AffectTransition(b,"work","proposal","a"),authorized=True)
`,db],{encoding:'utf8'});
  assert.equal(seed.status,0,seed.stderr);
  const sha=()=>createHash('sha256').update(readFileSync(db)).digest('hex');
  const before=sha();
  const cfg={python:py,dbPath:db,principal:'fixture',scope:'private',privateSessionId:'owner-session',
    allowedEpisodes:[['work','proposal'],['home','proposal']],enabled:true,privateProfile:true,ownerConsent:true,maxAgeMs:60000};
  const preflight=createContextPreflight(cfg);
  const request={sessionId:'owner-session',sourceKind:'direct-user',mode:'reply',context:'work',episode:'proposal',hiddenContextNeeded:true};
  const got=await preflight(request);
  assert.deepEqual(got,{suffix:'给简短具体建议。',model_calls:0,state_written:false,backend:'actual-python-cgk-next'});
  for(const change of [{sessionId:'other'},{sourceKind:'quote'},{sourceKind:'subagent'},{mode:'draft'},
      {hiddenContextNeeded:false},{episode:'unapproved'}]){
    assert.deepEqual(await preflight({...request,...change}),{suffix:'',model_calls:0,state_written:false,backend:'host-preflight-skip'});
  }
  assert.equal((await preflight({...request,context:'home'})).suffix,'');
  assert.equal((await createContextPreflight({...cfg,enabled:false})(request)).suffix,'');
  assert.equal((await createContextPreflight({...cfg,dbPath:join(folder,'missing.sqlite')})({...request,mode:'draft'})).backend,'host-preflight-skip');
  await assert.rejects(createContextPreflight({...cfg,principal:'other'})(request));
  await assert.rejects(createContextPreflight({...cfg,scope:'group'})(request));
  assert.equal(sha(),before);
  console.log('PASS actual Python read-only private episode preflight; exact session, draft/quote skip, no model or writes');
}finally{rmSync(folder,{recursive:true,force:true});}
