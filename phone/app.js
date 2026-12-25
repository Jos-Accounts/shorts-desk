/* Shorts Desk on the phone. The page talks straight to GitHub with a key that stays on this device.
   First half: the same state the PC app builds (desk.py). Second half: the screens. */
'use strict';
const REPO=`${location.hostname.split('.')[0]}/${location.pathname.split('/')[1]}`;   // this page's own project
const API='https://api.github.com',RAW='https://raw.githubusercontent.com';
const MAKERS={quran:'make-quran.yml',hadith:'make-hadith.yml'},DATA='phone-data.yml',DATA_NAME='Phone app data';
const BASE=5,MOST=10,TZ='+03:00',MIN=6e4,DAY=864e5;
const STEPS=['Getting ready','Choosing hadiths and writing the text','Recording the voices','Rendering the videos','Choosing passages','Finding background footage','Adding the recitation and rendering','Saving'];
const store={get:k=>{try{return localStorage.getItem(k)}catch{return null}},set:(k,v)=>{try{v==null?localStorage.removeItem(k):localStorage.setItem(k,v)}catch{}}};
let key=store.get('desk-key');

/* ---------- GitHub ---------- */
class Oops extends Error{constructor(t,status){super(t);this.status=status}}
async function gh(path,{method='GET',body,raw}={}){
  let r;
  try{r=await fetch(`${API}/repos/${REPO}${path}`,{method,cache:'no-cache',body:body&&JSON.stringify(body),
    headers:{Authorization:`Bearer ${key}`,Accept:raw?'application/vnd.github.raw+json':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'}})}
  catch{throw new Oops('No internet connection',0)}
  if(r.status===401)throw new Oops('The key is wrong or has expired',401);
  if(!r.ok){
    let t='';try{t=(await r.json()).message}catch{}
    if(r.status===403&&/rate limit/i.test(t))throw new Oops('GitHub asks to slow down. Try again in a few minutes.',429);
    if(r.status===403)throw new Oops('The key is missing a permission. Make a new key with Contents and Actions set to "Read and write".',403);
    throw new Oops(t||`GitHub answered ${r.status}`,r.status);
  }
  return raw?r.text():r.status===204?null:r.json().catch(()=>null);
}

let snap=null;                 // {sha, tree, files: Map path -> {sha,size}}
async function snapshot(){
  const b=await gh('/branches/main'),sha=b.commit.sha,tree=b.commit.commit.tree.sha;
  if(snap?.sha===sha)return snap;
  const t=await gh(`/git/trees/${tree}?recursive=1`);
  if(t.truncated)throw new Oops('The project has too many files to read');
  return snap={sha,tree,files:new Map(t.tree.filter(f=>f.type==='blob').map(f=>[f.path,{sha:f.sha,size:f.size}]))};
}
const blobs=new Map();          // file contents never change for the same sha
async function text(s,path){
  const f=s.files.get(path);
  if(!f)return null;
  if(!blobs.has(f.sha)){
    const p=(async()=>{
      const box='caches' in window?await caches.open('desk-files').catch(()=>null):null,at=`${location.origin}/_blob/${f.sha}`;
      const hit=await box?.match(at);
      if(hit)return hit.text();
      const t=await gh(`/git/blobs/${f.sha}`,{raw:true});
      box?.put(at,new Response(t)).catch(()=>{});
      return t;
    })();
    blobs.set(f.sha,p);p.catch(()=>blobs.delete(f.sha));
  }
  return blobs.get(f.sha);
}
async function read(s,path,other){
  const t=await text(s,path);
  if(t==null)return other;
  try{return JSON.parse(t.replace(/^\uFEFF/,''))}catch{return other}
}

/* ---------- state, same rules as desk.py ---------- */
const riyadh=(t=Date.now())=>new Date(+t+3*36e5).toISOString();   // read it as Riyadh wall time
const dayOf=t=>riyadh(t).slice(0,10);
const plus=(d,n)=>new Date(Date.parse(d+'T00:00:00Z')+n*DAY).toISOString().slice(0,10);
const when=(d,time)=>Date.parse(`${d}T${time}:00${TZ}`);

function titleOf(a,e){
  const c=e.caption||'';
  if(a==='quran'){
    let m=c.match(/^(.+? \d+:\d+(?:-\d+)?) · /m);
    if(m)return m[1];
    m=e.file.match(/^\d{4}-\d\d-\d\d_(\d+)-(\d+)(?:-(\d+))?/);
    return m?`Surah ${m[1]}, verse ${m[2]}${m[3]?`–${m[3]}`:''}`:e.file;
  }
  return (c||e.file).split('\n')[0].replace(/\s*(?:🤍|حديث صحيح|[\u{1F300}-\u{1FAFF}\u2600-\u27bf\ufe0f])+\s*/gu,' ').trim();
}
function linksIn(lines){
  const out={instagram:{},tiktok:{}};
  for(const l of lines||[]){const m=l.match(/Posted( TikTok)?: (\S+\.mp4) .*?(https:\/\/\S+?)["',]*$/);if(m)out[m[1]?'tiktok':'instagram'][m[2]]=m[3]}
  return out;
}
async function draftsOf(a,s){
  if(a==='quran'){
    const [sched,list]=await Promise.all([read(s,'schedule.json',{}),read(s,'quran/drafts.json',[])]);
    const dated=new Set((sched.videos||[]).map(e=>e.file));
    return list.filter(d=>!dated.has(d.file)).map(d=>({...d,title:titleOf('quran',d),note:[d.seconds?`${Math.round(d.seconds)} s`:'',d.theme||''].filter(Boolean).join(' · ')}));
  }
  const files=[...s.files].filter(([p])=>/^hadith\/drafts\/[^/]+\.mp4$/.test(p)).sort(([x],[y])=>x<y?-1:1);
  const out=await Promise.all(files.map(async([p,f])=>{
    const file=p.split('/').pop(),meta=await read(s,`hadith-render/meta/${file.slice(7,-7)}.json`);
    return meta&&{file,size:f.size,caption:meta.caption,kind:'regular',title:meta.hook,note:meta.sourceEn};
  }));
  return out.filter(Boolean);
}
async function accountState(a,s,posts){
  const base=a==='quran'?'':'hadith/';
  const [cfg,schedule,posted,health]=await Promise.all([read(s,base+'config.json',{}),read(s,base+'schedule.json',{}),read(s,base+'posted.json',{}),a==='hadith'?read(s,'hadith/health.json',{}):{}]);
  const sched=schedule.videos||[],plats=[...(cfg.platforms||[])],time=cfg.post_time||'21:00';
  for(const p of cfg.optional_platforms||[])if(Object.values(posted).some(r=>p in r))plats.push(p);
  const links=linksIn(health.info);
  if(a==='hadith')for(const [p,l] of Object.entries(posts?.links||{}))Object.assign(links[p]??={},l);
  const t=Date.now(),today=dayOf(t),byDay={},problems=[];
  for(const e of sched)byDay[e.date.slice(0,10)]??=e;
  const state=day=>{
    const rec=posted[day]||{};let entry=byDay[day];
    if(rec.file)entry=sched.find(e=>e.file===rec.file)||entry||{file:rec.file};
    if(!entry)return null;
    const due=when(day,time),out={};
    for(const p of plats){
      const r=rec[p],at=r?.due?Date.parse(r.due):due;
      if(!r)out[p]=due<=t?'missing':'waiting';
      else if(at>t)out[p]='queued';
      else if(a==='hadith')out[p]=links[p]?.[entry.file]?'published':'unconfirmed';
      else if(posts?.queued&&Date.parse(posts.at)>at+30*MIN)out[p]=(posts.queued[p]||[]).some(d=>Math.abs(Date.parse(d)-at)<12e4)?'stuck':'published';
      else out[p]='unconfirmed';
    }
    return {date:day,file:entry.file,title:titleOf(a,entry),time,platforms:out,caption:entry.caption||'',
      links:Object.fromEntries(Object.keys(links).filter(p=>links[p][entry.file]).map(p=>[p,links[p][entry.file]]))};
  };
  for(const day of [plus(today,-1),today])for(const [p,x] of Object.entries(state(day)?.platforms||{}))
    if(x==='missing'||x==='stuck')problems.push(`${day}: ${p} ${x==='missing'?'was never queued':'is stuck in Buffer'}`);
  problems.push(...(health.problems||[]));
  if(a==='hadith'&&health.checked_at&&t-Date.parse(health.checked_at)>30*36e5)problems.push('The daily Hadith health check on GitHub has not run for 30+ hours');
  const future=Object.keys(byDay).filter(d=>d>today).sort();
  if(future.length<7)problems.push(`Only ${future.length} video${future.length!==1?'s':''} left after today. Make and approve new ones.`);
  return {today:state(today),upcoming:future.slice(0,14).map(state).filter(Boolean),left:future.length,last:future.at(-1)||null,post_time:time,platforms:plats,problems};
}

const asked=(()=>{try{return JSON.parse(store.get('desk-asked'))||{}}catch{return {}}})();   // when a button was pressed, until GitHub lists the run; kept over a reload
const keepAsked=()=>store.set('desk-asked',JSON.stringify(asked));
const runOf=r=>({id:r.id,workflowName:r.name,title:r.display_title,status:r.status,conclusion:r.conclusion,createdAt:r.created_at,updatedAt:r.updated_at,url:r.html_url});
const known={};                 // finished runs do not change
async function jobOf(r){
  if(known[r.id])return known[r.id];
  const {jobs}=await gh(`/actions/runs/${r.id}/jobs`),job=jobs.find(j=>j.name.startsWith('Make'));
  const out={job:job?.id,steps:(job?.steps||[]).filter(s=>STEPS.includes(s.name)).map(s=>({name:s.name,state:s.status!=='completed'?s.status:s.conclusion}))};
  if(r.status==='completed')known[r.id]=out;
  return out;
}
async function whyFailed(id){
  try{
    const texts=(await gh(`/check-runs/${id}/annotations`)).filter(n=>n.annotation_level==='failure').map(n=>n.message);
    if(texts.some(t=>t.includes('lost communication')))return 'GitHub lost its machine halfway. Press the button to try again.';
    const own=texts.find(t=>!t.startsWith('Process completed'));
    if(own)return own;
  }catch{}
  return 'It stopped before it was finished. Press the button to try again; finished parts are kept.';
}
async function makingOf(a){
  const runs=(await gh(`/actions/workflows/${MAKERS[a]}/runs?per_page=12`)).workflow_runs.map(runOf),top=runs[0];
  if(asked[a]){
    if(top&&Date.parse(top.createdAt)>=asked[a]-15e3){delete asked[a];keepAsked()}
    else if(Date.now()-asked[a]>12e4){delete asked[a],keepAsked();return {state:'failed',why:'GitHub did not start the video maker. Press the button again.',url:`https://github.com/${REPO}/actions`}}
    else return {state:'starting',steps:[],count:null};
  }
  if(!top)return {state:'idle'};
  const size=r=>+(r.title.match(/Make (\d+)/)||[0,1])[1],good=runs.filter(r=>r.conclusion==='success');
  const spent=r=>(Date.parse(r.updatedAt)-Date.parse(r.createdAt))/MIN-BASE,sum=f=>good.reduce((t,r)=>t+f(r),0);
  const out={url:top.url,at:top.createdAt,count:size(top),id:top.id,base:BASE,each:good.length?Math.round(Math.max(sum(spent)/sum(size),1)*10)/10:null};
  if(top.status!=='completed')return {...out,state:'running',steps:(await jobOf(top).catch(()=>({steps:[]}))).steps};
  if(top.conclusion==='failure'&&Date.now()-Date.parse(top.updatedAt)<2*DAY){
    const j=await jobOf(top).catch(()=>({}));
    return {...out,state:'failed',why:j.why??=await whyFailed(j.job)};
  }
  return {...out,state:'idle'};
}
function unfixed(runs){
  const latest={};
  for(const r of runs)if(r.status==='completed'&&!['skipped','cancelled'].includes(r.conclusion))latest[r.workflowName]??=r;
  return Object.values(latest).filter(r=>r.conclusion!=='success'&&Date.now()-Date.parse(r.createdAt)<26*36e5);
}
async function getState(){
  const s=await snapshot();
  const [occasions,posts,stats,checks,all,...rest]=await Promise.all([read(s,'quran/occasions.json',{}),read(s,'phone-data/posts.json',null),read(s,'phone-data/stats.json',{at:null,days:{}}),read(s,'phone-data/checks.json',{}),gh('/actions/runs?per_page=80'),
    makingOf('quran'),makingOf('hadith'),draftsOf('quran',s),draftsOf('hadith',s)]);
  const [quran,hadith]=await Promise.all([accountState('quran',s,posts),accountState('hadith',s,posts)]);
  const runs=all.workflow_runs.map(runOf),checking=runs.some(r=>r.workflowName===DATA_NAME&&r.status!=='completed')||Date.now()-(asked.data||0)<2e4;
  const out={months:Object.entries(occasions.asked||{}).filter(([m])=>!occasions.confirmed[m]&&!(asked.month?.[0]===m&&Date.now()-asked.month[1]<3*MIN)).map(([m,x])=>({m,days:x.days})),checks,accounts:{quran,hadith},stats:stats.days,stats_at:stats.at,checked_at:posts?.at||null,runs:runs.slice(0,60),failed:unfixed(runs),
    making:{quran:rest[0],hadith:rest[1]},drafts:{quran:rest[2],hadith:rest[3]},most:MOST,checking};
  // One automatic check once a post is 30 minutes past its time.
  for(const x of [quran.today,hadith.today]){
    if(!x||checking||!Object.values(x.platforms).includes('unconfirmed'))continue;
    const due=when(x.date,x.time);
    if(Date.now()>due+31*MIN&&!(posts&&Date.parse(posts.at)>due+30*MIN)&&Date.now()-(+store.get('desk-tried')||0)>30*MIN){
      store.set('desk-tried',Date.now());act.check('posts').catch(()=>{});break;
    }
  }
  return out;
}

/* ---------- actions ---------- */
const start=(file,inputs)=>gh(`/actions/workflows/${file}/dispatches`,{method:'POST',body:{ref:'main',inputs}});
const act={
  async make(a,n){
    if(!(n>=1&&n<=MOST))throw new Oops(`Choose between 1 and ${MOST} videos`);
    if(['starting','running'].includes((await makingOf(a)).state))throw new Oops('Videos are already being made for this account');
    await start(MAKERS[a],{count:String(n)});asked[a]=Date.now();keepAsked();
  },
  async month(m,d){await start('occasions.yml',{answer:`${m}|${d}`});asked.month=[m,Date.now()]},
  async stop(a){
    const m=await makingOf(a);
    if(m.state!=='running')throw new Oops('Nothing is being made right now');
    await gh(`/actions/runs/${m.id}/cancel`,{method:'POST'});
  },
  async check(what){await start(DATA,{what});asked.data=Date.now()},
  /* Approve: the next free days. Refuse: out of the list. One commit, and only if nothing else changed meanwhile. */
  async decide(a,files,keep,why){
    const base=a==='quran'?'':'hadith/',json=(v,n)=>JSON.stringify(v,null,n)+'\n';
    for(let n=0;;n++){
      const s=await snapshot(),waiting=new Map((await draftsOf(a,s)).map(d=>[d.file,d])),put=[];
      if(!files.length||files.some(f=>!waiting.has(f)))throw new Oops('That video is no longer in the list. Refresh and try again.');
      const write=(path,content)=>put.push({path,mode:'100644',type:'blob',content});
      if(keep){
        const sched=await read(s,base+'schedule.json');
        if(!sched?.videos)throw new Oops('The schedule could not be read. Nothing was changed.');
        const list=[...sched.videos],taken=new Set(list.filter(e=>e.kind!=='extra').map(e=>e.date.slice(0,10)));
        let day=dayOf();
        for(const f of files){
          const d=waiting.get(f);
          do day=plus(day,1);while(taken.has(day));
          list.push({date:day,file:f,size:d.size,caption:d.caption,kind:d.kind,...(a==='quran'?{plan_id:d.plan_id}:{})});
        }
        list.sort((x,y)=>x.date<y.date?-1:x.date>y.date?1:0);
        write(base+'schedule.json',json({...sched,videos:list},a==='quran'?1:2));
      }else{
        // Voice, Hadith: the text stays, only the recording goes, so the next batch reads the same hadith again.
        const again=a==='hadith'&&why==='voice';
        if(!again)write(`${a}/rejected.json`,json([...await read(s,`${a}/rejected.json`,[]),...(a==='quran'?files:files.map(f=>f.slice(7,-7)))],1));
        if(why){   // refusals.json: read by quran-make/make.py and maker/hadith.py
          const said=[...await read(s,'refusals.json',[])],seen=await read(s,'keep-ready.json');
          for(const f of files){
            const name=f.slice(7,-7),meta=a==='hadith'?await read(s,`hadith-render/meta/${name}.json`):null;
            said.push({date:dayOf(),account:a,file:f,reason:why,...(a==='quran'?{clips:waiting.get(f).clips||[]}:{scene:meta?.scene||''})});
            if(again)for(const x of ['mp3','json'])if(s.files.has(`hadith-voice/out/${name}.${x}`))put.push({path:`hadith-voice/out/${name}.${x}`,mode:'100644',type:'blob',sha:null});
            if(seen?.[a]?.seen)delete seen[a].seen[f];   // the new recording waits its own 24 hours
          }
          write('refusals.json',json(said,1));
          if(again&&seen)write('keep-ready.json',json(seen,1));
        }
      }
      if(a==='quran')write('quran/drafts.json',json((await read(s,'quran/drafts.json',[])).filter(d=>!files.includes(d.file)),1));
      else for(const f of files){
        put.push({path:`hadith/drafts/${f}`,mode:'100644',type:'blob',sha:null});
        if(keep)put.push({path:`hadith/videos/${f}`,mode:'100644',type:'blob',sha:s.files.get(`hadith/drafts/${f}`).sha});
      }
      const tree=await gh('/git/trees',{method:'POST',body:{base_tree:s.tree,tree:put}});
      const who={name:'shorts-desk',email:'372380637+Jos-Accounts@users.noreply.github.com',date:new Date().toISOString()};
      const c=await gh('/git/commits',{method:'POST',body:{message:`${a[0].toUpperCase()+a.slice(1)}: ${keep?'schedule':'refuse'} ${files.length} video${files.length>1?'s':''}`,tree:tree.sha,parents:[s.sha],author:who,committer:who}});
      try{await gh('/git/refs/heads/main',{method:'PATCH',body:{sha:c.sha,force:false}});return}
      catch(e){if(e.status!==422&&e.status!==409||n>=4)throw e;await new Promise(r=>setTimeout(r,1500))}   // something else was saved first: start over
    }
  }
};
async function testKey(k){
  const old=key;key=k;
  try{
    await gh('/branches/main');
    await gh('/git/blobs',{method:'POST',body:{content:'key test',encoding:'utf-8'}});
    try{await gh(`/actions/workflows/${DATA}/dispatches`,{method:'POST',body:{ref:'no-such-branch'}})}catch(e){if(e.status!==422)throw e}
  }catch(e){key=old;throw e}
}

/* ---------- screens ---------- */
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const many=(n,w)=>`${n} ${w}${n===1?'':'s'}`;
const ACC={quran:{name:'Quran'},hadith:{name:'Hadith'}},KEYS=Object.keys(ACC);
const PLAT={instagram:'Instagram',tiktok:'TikTok',youtube:'YouTube',facebook:'Facebook'};
const SAY={published:'published',queued:'ready to post',unconfirmed:'sent, checking',waiting:'planned',missing:'was not queued',stuck:'is stuck'};
const JOBS={'Daily post':'Quran: posting','Haditho_97 via Buffer (Instagram + TikTok)':'Hadith: posting','Haditho_97 daily health check':'Hadith: check that posts went out',
  'Buffer queue (Quran, read-only)':'Quran: check that posts went out','Make Quran videos':'Quran: making videos','Make Hadith videos':'Hadith: making videos',
  'Re-queue with new captions (Quran)':'Quran: update queued posts','Haditho_97 re-queue (all platforms)':'Hadith: update queued posts','Haditho_97 re-queue with new captions':'Hadith: update queued captions',
  [DATA_NAME]:'Pictures, followers and post check','Publish phone app':'Phone app: new version','Phone previews':'Phone app: Quran videos to watch','Keep 5 ready':'Daily check: at least 5 videos ready','Evening message':'Evening message on Telegram','Missing post alert':'Check that posts went out','Morning message':'Morning message on Telegram','Friday story':'Story for the night of Friday','Occasion stories':'Stories for religious occasions'};
const MONTHS={'09':'Ramadan','10':'Shawwal (Eid al-Fitr)','12':'Dhu al-Hijjah','01':'Muharram'};
const VIEWS=['Home','Review','Schedule','Activity'];
let S=null,view=VIEWS.includes(location.hash.slice(1))?location.hash.slice(1):'Home',want={quran:3,hadith:3},all=false,busy=false,playing=null,offline='';
const shown={};

const thumb=f=>{const p=`phone-data/thumbs/${f.replace(/\.mp4$/,'')}.jpg`,x=snap?.files.get(p);return x?`${RAW}/${REPO}/main/${p}?v=${x.sha.slice(0,8)}`:''};
const img=(f,lazy)=>{const u=thumb(f);return u?`<img src="${esc(u)}" alt="" ${lazy?'loading="lazy"':''}>`:''};
const day=d=>new Date(d+'T12:00:00+03:00').toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short',timeZone:'Asia/Riyadh'});
const stamp=d=>d?new Date(d).toLocaleString('en-GB',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZone:'Asia/Riyadh'}):'never';
const span=m=>{m=Math.max(1,Math.round(m));return m<60?`${m} min`:`${Math.floor(m/60)} h${m%60?` ${m%60} min`:''}`};

function mount(sel,html){if(shown[sel]!==html){shown[sel]=html;$(sel).innerHTML=html}}
function toast(t){const el=$('#toast');el.textContent=t;el.classList.add('on');clearTimeout(toast.t);toast.t=setTimeout(()=>el.classList.remove('on'),5000)}
async function doing(work,done){
  if(busy)return false;
  busy=true;draw();
  let error;
  try{await work()}catch(e){error=e.message;if(e.status===401)signOut(e.message)}
  busy=false;
  toast(error||done);
  await load();
  return !error;
}

function today(a){
  const t=S.accounts[a].today;
  if(!t)return ['Nothing planned for today',''];
  const v=Object.values(t.platforms);
  if(v.some(s=>s==='missing'||s==='stuck'))return ['Today needs attention',t.title];
  if(v.length&&v.every(s=>s==='published'))return ["Today's video is out",t.title];
  if(v.includes('unconfirmed')||v.includes('published'))return ["Today's video was sent",t.title];
  const left=(when(t.date,t.time)-Date.now())/MIN;
  return [left>0?`Posts at ${t.time}, in ${span(left)}`:`Posts today at ${t.time}`,t.title];
}
function followers(a){
  const days=Object.keys(S.stats).sort();
  return ['tiktok','instagram'].map(p=>{
    const have=days.filter(d=>S.stats[d]?.[a]?.[p]);
    if(!have.length)return `<div><b>–</b><span class="soft small">${PLAT[p]} followers</span></div>`;
    const last=have.at(-1),now=S.stats[last][a][p].followers;
    const from=have.find(d=>(new Date(last)-new Date(d))/DAY<=7),diff=now-S.stats[from][a][p].followers;
    return `<div><b class="num">${now}</b><span class="soft small">${PLAT[p]} followers${diff?`, ${diff>0?'+':'−'}${Math.abs(diff)} this week`:''}</span></div>`;
  }).join('');
}
/* one clear sign on every page: is something being made right now? */
function live(){
  const on=KEYS.filter(a=>['starting','running'].includes(S.making[a].state));
  if(!on.length)return '<div class="live"><i></i><b>Ready</b><span class="soft">Nothing is being made now</span></div>';
  return on.map(a=>{
    const m=S.making[a],i=m.steps.findIndex(s=>s.state==='in_progress');
    return `<div class="live on ${a}" role="status"><i></i><b>Working: ${m.count?many(m.count,`${ACC[a].name} video`):`${ACC[a].name}, starting`}</b><span>${i>=0?`Step ${i+1} of ${m.steps.length}: ${esc(m.steps[i].name)}`:'Waiting for GitHub'}${m.at?`, ${span((Date.now()-new Date(m.at))/MIN)} so far`:''}</span></div>`;
  }).join('');
}
function maker(a){
  const m=S.making[a],n=want[a];
  if(m.state==='starting'||m.state==='running'){
    const i=m.steps.findIndex(s=>s.state==='in_progress'),done=m.steps.length&&m.steps.every(s=>s.state==='success');
    const now=i>=0?m.steps[i].name:done?'Finishing':m.steps.some(s=>!['queued','pending'].includes(s.state))?'Working':'Waiting for GitHub to start';
    const gone=m.at?(Date.now()-new Date(m.at))/MIN:0,total=m.each?m.base+m.each*m.count:null;
    const steps=m.steps.length?m.steps:Array(5).fill({state:'queued'});
    return `<div class="run">
      <div class="top"><b>${m.count?`Making ${many(m.count,'video')}`:'Starting'}</b><span class="soft small num">${m.at?`${span(gone)} so far${total?`, usually about ${span(total)}`:''}`:''}</span></div>
      <div class="track" role="img" aria-label="Step ${Math.max(i,0)+1} of ${steps.length}">${steps.map(s=>`<i class="${esc(s.state)}"></i>`).join('')}</div>
      <div class="top"><span role="status">${esc(now)}…</span>${m.state==='running'?`<button class="btn quiet bad" data-do="stop" data-a="${a}" ${busy?'disabled':''}>Stop</button>`:''}</div>
      <p class="soft small">This runs on GitHub. You can close this page.</p></div>`;
  }
  return `${m.state==='failed'?`<p class="why"><b>The last batch did not finish.</b> ${esc(m.why)} <a class="small" href="${esc(m.url)}" target="_blank" rel="noopener">Details</a></p>`:''}
    <div class="make">
      <div class="step"><button data-do="less" data-a="${a}" aria-label="Fewer videos" ${n<=1?'disabled':''}>−</button><output class="num">${n}</output><button data-do="more" data-a="${a}" aria-label="More videos" ${n>=S.most?'disabled':''}>+</button></div>
      <button class="btn main" data-do="make" data-a="${a}" ${busy?'disabled':''}>Make ${many(n,'new video')}</button>
      <span class="soft small">${m.each?`About ${span(m.base+m.each*n)} on GitHub`:'Runs on GitHub'}</span>
    </div>`;
}
function account(a){
  const s=S.accounts[a],t=s.today,[head,sub]=today(a),d=S.drafts[a].length;
  const inside=`${t?img(t.file):''}<span class="who"><b>${ACC[a].name}</b></span>`;
  return `<section class="panel ${a}" aria-label="${ACC[a].name}">
    ${t?`<button class="banner" data-do="play" data-a="${a}" data-f="${esc(t.file)}" aria-label="Play today's ${ACC[a].name} video">${inside}</button>`:`<div class="banner">${inside}</div>`}
    <div class="body">
      <h2>${esc(head)}</h2>
      <p class="soft now"><bdi>${esc(sub)}</bdi></p>
      <div class="plats">${t?Object.entries(t.platforms).map(([p,x])=>`<span><span class="dot ${x}"></span>${t.links[p]?`<a href="${esc(t.links[p])}" target="_blank" rel="noopener">${PLAT[p]||p}</a>`:PLAT[p]||p} <span class="soft">${SAY[x]}</span></span>`).join(''):'<span class="soft">Make and approve videos to fill the schedule.</span>'}</div>
      <div class="facts">
        <button data-do="go" data-v="Schedule"><b class="num ${s.left<7?'low':''}">${s.left}</b><span class="soft small">${s.last?`${s.left===1?'day':'days'} ready, until ${day(s.last).replace(/^\S+ /,'')}`:'days ready'}</span></button>
        <button data-do="go" data-v="Review"><b class="num">${d}</b><span class="soft small">waiting for your approval</span></button>
        ${followers(a)}
      </div>
      ${maker(a)}
    </div></section>`;
}
const pic=(a,v)=>`<button class="pic" data-do="play" data-a="${a}" data-f="${esc(v.file)}" aria-label="Play ${esc(v.title)}">${img(v.file,true)}</button>`;

const views={
  Home:()=>`<div class="two">${KEYS.map(account).join('')}</div>
    <p class="foot soft small">Followers read ${stamp(S.stats_at)}. Posts checked ${stamp(S.checked_at)}.<br>
    <button class="btn" data-do="check" ${S.checking||busy?'disabled':''}>${S.checking?'Checking, about 2 minutes…':'Check both now'}</button></p>`,
  Review(){
    if(!KEYS.some(a=>S.drafts[a].length))return `<div class="empty"><b>Nothing to review</b><span class="soft">New videos appear here when they are finished. Start some on the Home page.</span></div>`;
    return KEYS.filter(a=>S.drafts[a].length).map(a=>{
      const l=S.drafts[a];
      return `<section class="group ${a}"><div class="head"><div><h2>${ACC[a].name}</h2><span class="soft">${many(l.length,'video')} to review</span></div>
        ${l.length>1?`<button class="btn" data-do="yesall" data-a="${a}" ${busy?'disabled':''}>Approve all ${l.length}</button>`:''}</div>
        <div class="grid">${l.map(v=>`<div class="v">${pic(a,v)}<p class="t" dir="auto" title="${esc(v.title)}">${esc(v.title)}</p><p class="soft small">${esc(v.note)}</p>
          <div class="acts"><button class="btn" data-do="yes" data-a="${a}" data-f="${esc(v.file)}" ${busy?'disabled':''}>Approve</button><button class="btn quiet bad" data-do="no" data-a="${a}" data-f="${esc(v.file)}" ${busy?'disabled':''}>Refuse</button></div></div>`).join('')}</div></section>`}).join('');
  },
  Schedule:()=>`<div class="two">${KEYS.map(a=>{
    const s=S.accounts[a],rest=s.left-s.upcoming.length;
    return `<section class="panel list ${a}"><div class="head"><h2>${ACC[a].name}</h2><span class="soft small">every day at ${esc(s.post_time)}</span></div>
      ${s.upcoming.length?`<ul>${s.upcoming.map(v=>{const x=Object.values(v.platforms),k=x.length&&x.every(p=>p==='queued')?'queued':'waiting';
        return `<li>${pic(a,v)}<div class="cut"><p dir="auto">${esc(v.title)}</p><p class="soft small">${day(v.date)}</p></div><span class="soft small"><span class="dot ${k}"></span>${SAY[k]}</span></li>`}).join('')}</ul>
      ${rest>0?`<p class="soft small pad">and ${many(rest,'more video')} until ${day(s.last)}</p>`:''}`:'<p class="soft pad">Nothing planned after today.</p>'}</section>`}).join('')}</div>`,
  Activity(){
    const since=Date.now()-7*DAY,by={};
    S.runs.filter(r=>new Date(r.createdAt)>since).forEach(r=>(by[r.workflowName]??=[]).push(r));
    const dot=r=>r.status!=='completed'?'busy':r.conclusion==='success'?'good':r.conclusion==='failure'?'failed':'';
    const row=(r,name,info)=>`<li><div class="cut"><p><span class="dot ${dot(r)}"></span><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(name)}</a></p><p class="soft small num">${info}</p></div></li>`;
    const rows=all?S.runs.map(r=>row(r,JOBS[r.workflowName]||r.workflowName,stamp(r.createdAt))).join('')
      :Object.entries(by).map(([w,l])=>{const bad=l.filter(r=>r.conclusion==='failure').length;
        return row(l[0],JOBS[w]||w,`${many(l.length,'run')}, ${bad?`${bad} failed`:'all fine'} · last ${stamp(l[0].createdAt)}`)}).join('');
    return `<section class="panel list rows"><div class="head"><h2>${all?'Every run':'Last 7 days'}</h2><button class="btn" data-do="all">${all?'Show summary':'Show every run'}</button></div><ul>${rows||'<li class="soft">No runs yet.</li>'}</ul></section>
      <section class="panel key"><div class="head"><div><h2>This device</h2><p class="soft small">Your key is saved only here. Remove it before you give the phone to someone else.</p></div>
      <button class="btn bad" data-do="out">Remove key</button></div></section>`;
  }
};

const link=`https://github.com/settings/personal-access-tokens/new?name=Shorts+Desk+phone&description=Phone+buttons&expires_in=365&contents=write&actions=write`;
function gate(note){
  document.body.classList.add('out');
  mount('#nav','');mount('#clock','');mount('#notes','');
  mount('#view',`<form class="panel gate" id="gate"><h2>Connect this device</h2>
    <p class="soft">The buttons work only with your own GitHub key. It is saved on this device and sent only to GitHub.</p>
    <ol class="soft"><li><a href="${link}" target="_blank" rel="noopener">Open the key page on GitHub</a></li><li>Under <b>Repository access</b> choose <b>Only select repositories</b>, then <b>${esc(REPO.split('/')[1])}</b>.</li>
    <li>Check that <b>Actions</b> and <b>Contents</b> say <b>Read and write</b>.</li><li>Press <b>Generate token</b>, copy it and paste it here.</li></ol>
    <label for="k">Key</label><input id="k" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="github_pat_…" required>
    <p class="why" id="bad" role="alert">${esc(note||'')}</p><button class="btn main">Connect</button></form>`);
}
function signOut(note){key=null;store.set('desk-key',null);S=null;snap=null;blobs.clear();'caches' in window&&caches.delete('desk-files').catch(()=>{});$('#player').open&&$('#player').close();gate(note)}
document.addEventListener('submit',async e=>{
  if(e.target.id!=='gate')return;
  e.preventDefault();
  const b=e.target.querySelector('button'),k=$('#k').value.trim();
  b.disabled=true;b.textContent='Checking…';$('#bad').textContent='';
  try{await testKey(k);key=k;store.set('desk-key',k);document.body.classList.remove('out');mount('#view','<div class="two"><div class="sk"></div><div class="sk"></div></div>');await load()}
  catch(x){$('#bad').textContent=x.message;b.disabled=false;b.textContent='Connect'}
});

function draw(){
  if(!key)return;
  mount('#clock',offline?`<span class="off">${esc(offline)}</span>`:'Riyadh '+riyadh().slice(11,16));
  if(!S)return;
  const n=KEYS.reduce((t,a)=>t+S.drafts[a].length,0);
  mount('#nav',VIEWS.map(v=>`<button data-do="go" data-v="${v}" ${v===view?'aria-current="page"':''}>${v}${v==='Review'&&n?`<i>${n}</i>`:''}</button>`).join(''));
  mount('#live',live());
  const bad=[...KEYS.flatMap(a=>S.accounts[a].problems.map(p=>`${ACC[a].name}: ${p}`)),
    ...S.failed.filter(r=>!/^Make /.test(r.workflowName)).map(r=>`${JOBS[r.workflowName]||r.workflowName} failed on GitHub (${stamp(r.createdAt)}).`)];
  mount('#notes',S.months.map(({m,days})=>`<section class="panel key"><div class="head"><div><h2>When does ${MONTHS[m.slice(-2)]} start?</h2><p class="soft small">Press the day of the official announcement. The occasion pictures follow it.</p></div></div><div class="whys pad">${days.map(d=>`<button class="btn" data-do="month" data-a="${m}" data-v="${d}" ${busy?'disabled':''}>${day(d)}</button>`).join('')}</div></section>`).join('')+(bad.length?`<div class="note">${bad.map(p=>`<p>${esc(p)}</p>`).join('')}</div>`:''));
  const html=views[view]();
  if(shown['#view']!==html){
    const el=document.activeElement,at=el?.closest('#view')&&el.dataset.do?{...el.dataset}:null;
    mount('#view',html);
    if(at)[...document.querySelectorAll('#view [data-do]')].find(b=>b.dataset.do===at.do&&b.dataset.a===at.a&&b.dataset.f===at.f)?.focus({preventScroll:true});
  }
}

let loading=null,timer;
function load(){
  if(!key)return Promise.resolve();
  return loading??=(async()=>{
    try{S=await getState();offline=''}
    catch(e){if(e.status===401)return signOut(e.message);console.error(e);offline=e.message||'Not connected, trying again';if(!S)mount('#view',`<div class="empty"><b>Could not load</b><span class="soft">${esc(offline)}</span></div>`)}
    draw();
  })().finally(()=>{loading=null;plan()});
}
function plan(){
  clearTimeout(timer);
  const quick=S&&(S.checking||KEYS.some(a=>['starting','running'].includes(S.making[a].state)));
  timer=setTimeout(()=>{if(!busy&&!document.hidden)load();else plan()},quick?1e4:6e4);
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!busy)load()});
setInterval(()=>{if(!document.hidden)draw()},3e4);

const WHY={quran:[['voice','Voice'],['picture','Picture','other backgrounds next time'],['words','Verses','other subjects next time']],
  hadith:[['voice','Voice','same hadith, new recording'],['picture','Picture','other scenes next time'],['words','Text','new texts will differ']]};
function askWhy(a,f){
  $('#ask').innerHTML=`<div class="ask"><h2>Why refuse it?</h2><p class="soft">Tap a reason and the video leaves the list.</p><div class="whys">${
    [...WHY[a],['','Something else']].map(([k,t,n])=>`<button class="btn" data-do="why" data-a="${a}" data-f="${esc(f)}" data-v="${k}"><b>${t}</b>${n?`<span class="soft small">${n}</span>`:''}</button>`).join('')
  }</div><div class="acts"><button class="btn quiet" data-do="noask">Cancel</button></div></div>`;
  $('#ask').showModal();
}
function ask(title,words,yes,go,bad){
  $('#ask').innerHTML=`<div class="ask"><h2>${esc(title)}</h2><p class="soft">${esc(words)}</p><div class="acts"><button class="btn quiet" data-do="noask">Cancel</button><button class="btn main ${bad?'danger':''}" data-do="yesask">${esc(yes)}</button></div></div>`;
  ask.go=go;$('#ask').showModal();
}

let film='';
async function source(a,f,video){
  const fail=()=>{const p=$('#player .cant');if(p&&playing?.f===f)p.hidden=false};
  video.addEventListener('error',fail);
  // handed over as a real video file, so every phone plays it. Quran: the small copy (phone-data/previews.py), because
  // GitHub sends the full file as a download and phones refuse that inside a page.
  const path=a==='quran'?null:['hadith/drafts/','hadith/videos/'].map(p=>p+f).find(p=>snap.files.has(p));
  const from=a==='quran'?`${RAW}/${REPO}/previews/${encodeURIComponent(f)}`:path&&`${RAW}/${REPO}/main/${path}?v=${snap.files.get(path).sha.slice(0,8)}`;
  {
    try{
      if(!from)throw 0;
      const r=await fetch(from);
      if(!r.ok)throw 0;
      const b=new Blob([await r.arrayBuffer()],{type:'video/mp4'});
      if(playing?.f!==f||!video.isConnected)return;
      film=URL.createObjectURL(b);video.src=film;
    }catch{if(a==='quran'&&playing?.f===f)video.src=release(f);else fail()}   // no small copy yet: try the full file
  }
  video.play?.().catch(()=>{});
}
const release=f=>`https://github.com/${REPO}/releases/download/videos/${encodeURIComponent(f)}`;
function free(){if(film){URL.revokeObjectURL(film);film=''}}
/* phone-data/checks.json, written by maker/verify.py */
function checkNote(a,f){
  const c=S.checks?.[f];
  if(!c)return `<p class="small soft">Automatic check: not done yet</p>`;
  const link=c.source?.startsWith('https://')?` <a href="${esc(c.source)}" target="_blank" rel="noopener">See the source</a>`:'';
  const text=!c.text?'Text: could not be compared yet':c.text.length?`<b class="why">Text: ${esc(c.text.join('; '))}</b>`:'✓ Text matches the source';
  const film=!c.video?'Picture and sound: not checked yet':c.video.length?`<b class="why">${esc(c.video.join('; '))}</b>`:'✓ Picture and sound are fine';
  return `<p class="small" dir="auto">${text}.${link}<br>${film}</p>`;
}
function play(a,f){
  const drafts=S.drafts[a],draft=drafts.find(v=>v.file===f),v=draft||[S.accounts[a].today,...S.accounts[a].upcoming].find(x=>x?.file===f);
  if(!v)return;
  free();playing={a,f};
  const i=drafts.indexOf(draft),away=a==='quran'?release(f):`https://github.com/${REPO}/blob/main/hadith/${draft?'drafts':'videos'}/${encodeURIComponent(f)}`;
  $('#player').className=a;
  $('#player').innerHTML=`<div class="play"><div class="screen"><video poster="${esc(thumb(f))}" controls playsinline preload="auto"></video></div>
    <div class="side"><div class="close"><span class="soft small">${draft?`${i+1} of ${drafts.length} to review`:v.date?day(v.date):''}</span><button class="btn quiet" data-do="close">Close</button></div>
    <p class="cant why" hidden>This phone could not play it here. <a href="${esc(away)}" target="_blank" rel="noopener">Open the video on GitHub</a></p>
    <h2 dir="auto">${esc(v.title)}</h2>
    ${draft?`<div class="acts"><button class="btn main" data-do="yes" data-a="${a}" data-f="${esc(f)}">Approve</button><button class="btn quiet bad" data-do="no" data-a="${a}" data-f="${esc(f)}">Refuse</button>
      ${drafts.length>1?`<button class="btn quiet" data-do="next">Next</button>`:''}</div>`:''}
    ${checkNote(a,f)}
    <div class="cap" tabindex="0">${esc(v.caption||'')}</div></div></div>`;
  source(a,f,$('#player video'));
  if(!$('#player').open)$('#player').showModal();
}
$('#player').addEventListener('close',()=>{if($('#player').open)return;playing=null;free();$('#player').innerHTML=''});
async function decide(a,files,yes,why){
  const l=S.drafts[a],i=l.findIndex(v=>v.file===files[0]),next=playing&&(l[i+1]||l[i-1]);
  $('#player').querySelectorAll('.acts button').forEach(b=>b.disabled=true);
  const ok=await doing(()=>act.decide(a,files,yes,why),yes?`${files.length>1?`${files.length} videos`:'Video'} added to the schedule`:'Video refused');
  if(!playing||!S)return;
  if(!ok)play(a,files[0]);else if(next)play(a,next.file);else $('#player').close();
}
document.addEventListener('click',e=>{
  if(e.target.id==='player')return $('#player').close();
  const b=e.target.closest('[data-do]');if(!b)return;
  const {do:what,a,f,v}=b.dataset;
  ({
    go(){view=v;history.replaceState(null,'','#'+v);scrollTo(0,0);draw()},
    refresh:()=>doing(()=>{},'Up to date'),
    check:()=>doing(()=>act.check('all'),'Checking posts and followers'),
    month:()=>doing(()=>act.month(a,v),'Saved. Telegram confirms in a minute'),
    all(){all=!all;draw()},
    less(){want[a]--;draw()},more(){want[a]++;draw()},
    make:()=>doing(()=>act.make(a,want[a]),'Started on GitHub'),
    stop:()=>ask('Stop making videos?','Videos that are not finished yet will not appear.','Stop',()=>doing(()=>act.stop(a),'Stopping'),true),
    play:()=>play(a,f),
    close:()=>$('#player').close(),
    next(){const l=S.drafts[playing.a],i=l.findIndex(x=>x.file===playing.f);play(playing.a,l[(i+1)%l.length].file)},
    yes:()=>decide(a,[f],true),
    no:()=>askWhy(a,f),
    why(){$('#ask').close();decide(a,[f],false,v)},
    yesall:()=>ask(`Approve all ${S.drafts[a].length} ${ACC[a].name} videos?`,'They will be posted publicly, one a day, on the next free days.','Approve all',()=>decide(a,S.drafts[a].map(x=>x.file),true)),
    out:()=>ask('Remove the key from this device?','The buttons stop working here until you paste a key again.','Remove',()=>signOut(''),true),
    noask:()=>$('#ask').close(),
    yesask(){$('#ask').close();ask.go()}
  })[what]?.();
});
if(key)load();else gate();
