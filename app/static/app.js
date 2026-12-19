// Turn an error response into one readable sentence (FastAPI sends {"detail": ...}).
async function errorMessage(r){
  let body;
  try{body=await r.json()}catch(_){return `${r.status} ${r.statusText||'Request failed'}`}
  const d=body&&body.detail;
  if(typeof d==='string')return d;
  if(Array.isArray(d))return d.map(x=>`${(x.loc||[]).filter(p=>p!=='body').join('.')||'request'}: ${String(x.msg||'').replace(/^Value error, /,'')}`).join('; ');
  return `${r.status} Request failed`;
}
const api = async (path, options={}) => {
  const r = await fetch(path, {headers:{'Content-Type':'application/json'}, ...options});
  if(!r.ok) throw new Error(await errorMessage(r));
  return r.json();
};
const SCHEDULERS={cars:'CARS',fifo:'FIFO',round_robin:'Round Robin',least_loaded:'Least Loaded'};
const schedulerLabel=s=>SCHEDULERS[s]||String(s).toUpperCase();
const secs=v=>v===null||v===undefined?'—':Number(v).toLocaleString(undefined,{maximumFractionDigits:3})+' s';
const state={page:'overview',batches:[],workers:[],licenses:{},metrics:{},decisions:[],events:[],artifacts:{items:[]},comparison:{strategies:[],note:''}};
const $=s=>document.querySelector(s);
const badge=v=>`<span class="badge ${String(v).toLowerCase()}">${v||'-'}</span>`;
const fmt=n=>Number(n||0).toLocaleString(undefined,{maximumFractionDigits:2});

async function refresh(){
  try{
    const [batches,workers,licenses,metrics,decisions,events,artifacts,comparison]=await Promise.all([
      api('/api/v1/batches?limit=100'),api('/api/v1/workers'),api('/api/v1/licenses'),
      api('/api/v1/metrics'),api('/api/v1/scheduler/decisions?limit=100'),
      api('/api/v1/events?limit=100'),api('/api/v1/artifacts?limit=100'),
      api('/api/v1/scheduler/comparison')
    ]);
    Object.assign(state,{batches:batches.items||[],workers:workers.items||[],licenses,metrics,decisions:decisions.items||[],events:events.items||[],artifacts,comparison});
    $('#health-label').textContent='Backend healthy';
    try{render()}catch(err){console.error('Dashboard render failed',err)}
  }catch(e){$('#health-label').textContent='Backend unavailable';}
}
function overview(){
  const m=state.metrics;
  return `<div class="grid grid-4">
  ${metric('Submitted batches',m.submitted_batches)}${metric('Active tasks',m.running_tasks)}
  ${metric('Succeeded',m.successful_tasks,'success')}${metric('Failed',m.failed_tasks,'danger')}</div>
  <div class="grid grid-2" style="margin-top:16px"><div class="card"><h2>Task lifecycle</h2>${lifecycle(m.tasks_by_state||{})}</div>
  <div class="card"><h2>Worker capacity</h2><div class="split-list">${workerSummary()}</div></div></div>
  <div class="card" style="margin-top:16px"><h2>Recent batches</h2>${batchTable(state.batches.slice(0,8))}</div>`;
}
function metric(label,value,tone=''){return `<div class="card metric">${label}<strong>${fmt(value)}</strong><small>${tone==='success'?'Operational':tone==='danger'?(value?'Needs review':'Clear'):'Live state'}</small></div>`}
function lifecycle(counts){return Object.entries(counts).map(([k,v])=>`<div class="split-row"><span>${badge(k)}</span><strong>${v}</strong></div>`).join('')||'<div class="empty">No task state data</div>'}
function workerSummary(){return state.workers.map(w=>`<div class="split-row"><span>${w.id}<br><small>${w.tools.join(', ')}</small></span><strong>${badge(w.healthy?'healthy':'unhealthy')}</strong></div>`).join('')||'<div class="empty">No workers registered</div>'}
function progressBar(pct,status){const v=Math.min(100,Math.max(0,pct||0));return `<div class="progress ${String(status).toLowerCase()}" title="${fmt(v)}%"><i style="width:${v}%"></i></div><small>${fmt(v)}%</small>`}
function batchTable(rows){
  if(!rows.length)return '<div class="empty">No batches submitted</div>';
  return `<div class="table-wrap"><table class="table"><thead><tr><th>Batch</th><th>Scheduler</th><th>Status</th><th>Progress</th><th>Tasks</th><th>Created</th><th></th></tr></thead><tbody>${rows.map(b=>`<tr><td><strong>${esc(b.name)}</strong><br><small>${b.id}</small></td><td>${esc(schedulerLabel(b.scheduler))}</td><td>${badge(b.status)}</td><td style="min-width:110px">${progressBar(b.progress_percent,b.status)}</td><td>${Object.entries(b.status_counts||{}).map(([k,v])=>`${badge(k)} ${v}`).join(' ')}</td><td>${time(b.created_at)}</td><td><button class="btn secondary" onclick="openBatch('${b.id}')">Monitor</button></td></tr>`).join('')}</tbody></table></div>`;
}
function submitPage(){return `<div class="grid grid-2"><div class="card"><h2>Submit simulation workload</h2><form id="submit-form" class="form">
<div class="field"><label>Batch name</label><input id="batch-name" value="local-semiconductor-run" required></div>
<div class="grid grid-2"><div class="field"><label>Scheduler</label><select id="scheduler"><option value="cars">CARS</option><option value="fifo">FIFO</option><option value="round_robin">Round Robin</option><option value="least_loaded">Least Loaded</option></select></div><div class="field"><label>Duration (seconds)</label><input id="duration" type="number" min="0" max="3600" step="0.01" value="0.05"></div></div>
<div class="grid grid-2"><div class="field"><label>Candidate count</label><input id="candidate-count" type="number" min="1" max="100" value="3"></div><div class="field"><label>Failure attempts</label><input id="failures" type="number" min="0" max="20" value="0"></div></div>
<label><input id="pruning" type="checkbox"> Enable screening pruning</label><div class="field" id="threshold-field" hidden><label>Pruning threshold</label><input id="threshold" type="number" min="0" max="1" step="0.01" value="0.25"></div>
<div class="actions"><button class="btn" type="submit">Submit workload</button><button class="btn secondary" type="button" onclick="location.hash='batches'">View batches</button></div></form></div>
<div class="card"><h2>Workflow DAG</h2><div class="split-list"><div class="split-row"><span>1. Screening</span><span class="badge">synthetic</span></div><div class="split-row"><span>2. Circuit simulation</span><span class="badge">ngspice/synthetic</span></div><div class="split-row"><span>3. EM simulation</span><span class="badge">openEMS/synthetic</span></div><div class="split-row"><span>4. Parameter extraction</span><span class="badge">synthetic</span></div><div class="split-row"><span>5. Evaluation</span><span class="badge">synthetic</span></div></div></div></div>`}
async function submitForm(e){
 e.preventDefault();const count=+$('#candidate-count').value;
 const candidates=Array.from({length:count},(_,i)=>({name:`candidate-${i+1}`,parameters:{seed:i+1,adapters:{circuit:'synthetic',em:'synthetic'},resistance_ohm:1000+i*250}}));
 try{const b=await api('/api/v1/batches',{method:'POST',body:JSON.stringify({name:$('#batch-name').value,scheduler:$('#scheduler').value,synthetic_duration_seconds:+$('#duration').value,fail_first_attempts:+$('#failures').value,pruning_enabled:$('#pruning').checked,pruning_threshold:+$('#threshold').value,candidates})});toast(`Submitted batch ${b.id}`);state.page='batches';setPage('batches');}catch(e){toast(e.message)}
}
function batches(){return `<div class="card"><h2>Simulation batches</h2>${batchTable(state.batches)}</div>`}
function openBatch(id){state.selectedBatch=id;state.page='tasks';setPage('tasks')}
function currentBatch(){return state.batches.find(x=>x.id===state.selectedBatch)||state.batches[0]}
function tasks(){
 const b=currentBatch();
 if(!b)return '<div class="card"><div class="empty">Submit a workload to begin task monitoring</div></div>';
 return `<div class="card"><h2>Task monitor — ${esc(b.name)} ${badge(b.status)}</h2><div id="tasks-table">${tasksTable()}</div></div><div id="timeline"></div>`;
}
function tasksTable(){
 const b=currentBatch();if(!b)return '';
 return taskTable(b.candidates.flatMap(c=>c.tasks.map(t=>({...t,candidate:c.name}))));
}
function taskTable(rows){if(!rows.length)return '<div class="empty">No tasks</div>';return `<div class="table-wrap"><table class="table"><thead><tr><th>Candidate</th><th>Stage</th><th>State</th><th>Worker</th><th>Attempt</th><th>Error</th><th>Artifact</th><th></th></tr></thead><tbody>${rows.map(t=>`<tr><td>${esc(t.candidate)}</td><td>${t.kind}</td><td>${badge(t.state)}</td><td>${esc(t.worker_id||'-')}</td><td>${t.attempt||0}</td><td>${t.error?`<small class="err">${esc(String(t.error).slice(0,80))}</small>`:'-'}</td><td><small>${t.artifact_hash?t.artifact_hash.slice(0,12)+'…':'-'}</small></td><td><button class="btn secondary" onclick="showTimeline('${t.id}')">Details</button></td></tr>`).join('')}</tbody></table></div>`}
async function showTimeline(id){
 const box=$('#timeline');if(!box)return;
 box.innerHTML='<div class="card empty">Loading…</div>';
 try{box.innerHTML=timelineCard(await api(`/api/v1/tasks/${id}/timeline`))}
 catch(e){box.innerHTML=`<div class="card empty">${esc(e.message)}</div>`}
}
function timelineCard(t){
 const attempts=t.attempts.length?`<table class="table"><thead><tr><th>Attempt</th><th>Worker</th><th>Outcome</th><th>Error</th></tr></thead><tbody>${t.attempts.map(a=>`<tr><td>${a.attempt}</td><td>${esc(a.worker_id)}</td><td>${badge(a.outcome)}</td><td>${esc(a.error||'-')}</td></tr>`).join('')}</tbody></table>`:'<div class="hint">No execution attempts yet.</div>';
 const decisions=t.decisions.length?t.decisions.map(d=>decisionBlock(d,false)).join(''):'<div class="hint">No scheduling decisions recorded yet.</div>';
 const events=t.events.length?`<div class="log">${t.events.map(e=>`<div class="log-row">${time(e.created_at)}  [${esc(e.event_type)}]  ${esc(JSON.stringify(e.details))}</div>`).join('')}</div>`:'<div class="hint">No events recorded yet.</div>';
 return `<div class="card" style="margin-top:16px"><h2>Task timeline — ${esc(t.kind)} ${badge(t.state)}</h2><h3>Why the scheduler placed it where it did</h3>${decisions}<h3 style="margin-top:18px">Execution attempts</h3>${attempts}<h3 style="margin-top:18px">Events</h3>${events}</div>`;
}
function decisionBlock(d,showTask=true){
 const rej=Object.entries(d.rejected||{});
 return `<div class="decision"><div>${showTask?`<small>task ${esc(d.task_id.slice(0,8))} · ${time(d.created_at)}</small><br>`:''}${badge(d.worker_id?'placed':'waiting')} <strong>${esc(d.worker_id||'no worker yet')}</strong> · ${esc(schedulerLabel(d.strategy))}${d.score===null||d.score===undefined?'':` · score ${fmt(d.score)}`}</div><div class="why">${esc(d.reason)}</div>${rej.length?`<ul class="rejected">${rej.map(([w,r])=>`<li><b>${esc(w)}</b> — ${esc(r)}</li>`).join('')}</ul>`:''}</div>`;
}
function scheduler(){return `<div class="grid" style="grid-template-columns:2fr 1fr"><div class="card"><h2>Scheduling decisions</h2>${state.decisions.length?state.decisions.slice(0,30).map(d=>decisionBlock(d)).join(''):'<div class="empty">No decisions yet</div>'}</div><div class="card"><h2>Strategies</h2><div class="split-list"><div class="split-row"><span><strong>CARS</strong><br><small>Best fit: CPU/memory fit, tool affinity, free slots, past failures</small></span></div><div class="split-row"><span><strong>FIFO</strong><br><small>Oldest task, first eligible worker by ID</small></span></div><div class="split-row"><span><strong>Round Robin</strong><br><small>Rotates across eligible workers</small></span></div><div class="split-row"><span><strong>Least Loaded</strong><br><small>Most free CPU fraction — spreads work out</small></span></div></div></div></div>`}
function compareResults(){
 const rows=state.comparison.strategies||[];
 if(!rows.length)return '<div class="empty">No batches have run yet. Submit workloads with different schedulers, or run the demo below.</div>';
 const max=Math.max(...rows.map(r=>r.mean_batch_seconds||0),0.000001);
 return `<div class="table-wrap"><table class="table"><thead><tr><th>Strategy</th><th>Batches (finished)</th><th>Tasks</th><th>Succeeded</th><th>Failed</th><th>Cache hits</th><th>Mean queue wait</th><th>Mean execution</th><th style="min-width:170px">Mean batch time</th></tr></thead><tbody>${rows.map(r=>`<tr><td><strong>${esc(schedulerLabel(r.scheduler))}</strong></td><td>${r.batches} (${r.finished_batches})</td><td>${r.tasks}</td><td>${r.succeeded_tasks}</td><td>${r.failed_tasks}</td><td>${r.cache_hit_tasks}</td><td>${secs(r.mean_queue_wait_seconds)}</td><td>${secs(r.mean_execution_seconds)}</td><td><div class="hbar"><i style="width:${Math.round((r.mean_batch_seconds||0)/max*100)}%"></i></div><small>${secs(r.mean_batch_seconds)}</small></td></tr>`).join('')}</tbody></table></div>`;
}
function compare(){
 return `<div class="grid"><div class="card"><h2>Live comparison from real runs</h2><p class="hint">${esc(state.comparison.note||'')}</p><div id="compare-results">${compareResults()}</div></div>
 <div class="card"><h2>Run a comparison demo</h2><p class="hint">Submits one batch per strategy, one after another (so they do not compete for the same workers). Each batch gets its own comparison group so no strategy can reuse another strategy's cached results.</p>
 <div class="grid grid-4"><div class="field"><label>Candidates per batch</label><input id="demo-candidates" type="number" min="1" max="20" value="5"></div><div class="field"><label>Task duration (seconds)</label><input id="demo-duration" type="number" min="0" max="5" step="0.01" value="0.05"></div></div>
 <div class="actions" style="margin-top:14px;align-items:center"><button id="demo-run" class="btn" type="button">Run demo (4 batches)</button><span id="demo-status" class="hint"></span></div></div></div>`;
}
async function waitForBatch(id,timeoutMs=120000){
 const end=Date.now()+timeoutMs;
 while(Date.now()<end){
  const s=await api(`/api/v1/batches/${id}/status`);
  if(['SUCCEEDED','FAILED','PARTIAL','CANCELLED'].includes(s.status))return s;
  await new Promise(r=>setTimeout(r,400));
 }
 throw new Error('Timed out waiting for the batch to finish — are any workers running?');
}
async function runComparisonDemo(){
 const say=m=>{const el=$('#demo-status');if(el)el.textContent=m};
 const count=Math.max(1,Math.min(20,+$('#demo-candidates').value||5));
 const duration=Math.max(0,Math.min(5,+$('#demo-duration').value||0));
 const runId=Date.now().toString(36),strategies=Object.keys(SCHEDULERS);
 $('#demo-run').disabled=true;
 try{
  for(const [i,name] of strategies.entries()){
   say(`Running ${schedulerLabel(name)} (${i+1}/${strategies.length})…`);
   const candidates=Array.from({length:count},(_,k)=>({name:`candidate-${k+1}`,parameters:{seed:k+1,adapters:{circuit:'synthetic',em:'synthetic'},resistance_ohm:1000+k*250,comparison_group:`${runId}-${name}`}}));
   const b=await api('/api/v1/batches',{method:'POST',body:JSON.stringify({name:`compare-${name}-${runId}`,scheduler:name,synthetic_duration_seconds:duration,candidates})});
   await waitForBatch(b.id);
  }
  say('Done. The table above is calculated from these runs and any earlier batches.');toast('Comparison demo finished');
 }catch(e){say(`Stopped: ${e.message}`);toast(e.message)}
 finally{const btn=$('#demo-run');if(btn)btn.disabled=false;refresh()}
}
function workers(){return `<div class="grid grid-2">${state.workers.map(w=>`<div class="card"><h2>${esc(w.id)} ${badge(w.healthy?'healthy':'unhealthy')}</h2><div class="split-list"><div class="split-row"><span>CPU capacity</span><strong>${w.cpu_capacity}</strong></div><div class="split-row"><span>Memory</span><strong>${w.memory_mb} MB</strong></div><div class="split-row"><span>Concurrency</span><strong>${w.max_concurrency}</strong></div><div class="split-row"><span>Tools</span><strong>${w.tools.join(', ')}</strong></div></div></div>`).join('')||'<div class="card empty">No local workers registered</div>'}</div>`}
function licenses(){return `<div class="grid grid-4">${Object.entries(state.licenses).map(([name,v])=>`<div class="card metric">${esc(name)}<strong>${v.available}/${v.capacity}</strong><small>${v.leased} leased</small></div>`).join('')||'<div class="card">No license pools</div>'}</div>`}
function artifacts(){return `<div class="card"><h2>Artifact repository</h2><div class="table-wrap">${state.artifacts.items.length?`<table class="table"><thead><tr><th>SHA-256</th><th>Size</th><th>Storage</th><th>Created</th></tr></thead><tbody>${state.artifacts.items.map(a=>`<tr><td><small>${a.hash}</small></td><td>${a.size_bytes} bytes</td><td>${esc(a.path)}</td><td>${time(a.created_at)}</td></tr>`).join('')}</tbody></table>`:'<div class="empty">Artifacts appear after task completion</div>'}</div></div>`}
function logs(){return `<div class="card"><h2>Execution logs</h2><div class="log">${state.events.length?state.events.map(e=>`<div class="log-row">${time(e.created_at)}  [${esc(e.event_type)}]  ${e.task_id?`task=${e.task_id.slice(0,8)} `:''}${e.worker_id?`worker=${esc(e.worker_id)} `:''}${esc(JSON.stringify(e.details))}</div>`).join(''):'<div class="empty" style="color:#9aabc0">No execution events</div>'}</div></div>`}
function benchmarks(){return `<div class="card"><h2>Benchmark results</h2><div class="actions" style="margin-bottom:16px"><button class="btn" onclick="runBench()">Run 50-candidate benchmark</button></div><div id="benchmark-output"><div class="empty">Run the benchmark for measured local simulation results</div></div></div>`}
async function runBench(){const r=await api('/api/v1/benchmarks/run?candidates=50&seed=2026',{method:'POST'});const max=Math.max(...r.results.map(x=>x.makespan_seconds));$('#benchmark-output').innerHTML=`<div class="chart">${r.results.map(x=>`<div class="bar" style="height:${Math.max(8,x.makespan_seconds/max*180)}px"><b>${x.makespan_seconds}s</b><span>${x.strategy}</span></div>`).join('')}</div><div class="table-wrap" style="margin-top:36px"><table class="table"><thead><tr><th>Strategy</th><th>Makespan</th><th>Queue wait</th><th>CPU utilization</th></tr></thead><tbody>${r.results.map(x=>`<tr><td>${x.strategy}</td><td>${x.makespan_seconds}s</td><td>${x.mean_queue_wait_seconds}s</td><td>${fmt(x.worker_cpu_utilization*100)}%</td></tr>`).join('')}</tbody></table></div>`}
function settings(){return `<div class="grid grid-2"><div class="card"><h2>Local runtime</h2><div class="split-list"><div class="split-row"><span>Database</span><strong>SQLite</strong></div><div class="split-row"><span>Execution</span><strong>Local worker processes</strong></div><div class="split-row"><span>Artifact storage</span><strong>Local SHA-256 files</strong></div><div class="split-row"><span>API documentation</span><strong><a href="/docs" target="_blank">Open Swagger</a></strong></div></div></div><div class="card"><h2>Control plane health</h2><div class="split-list"><div class="split-row"><span>Workers</span><strong>${state.metrics.worker_count||0}</strong></div><div class="split-row"><span>Scheduled decisions</span><strong>${state.metrics.scheduling_decisions||0}</strong></div><div class="split-row"><span>Mean execution</span><strong>${fmt(state.metrics.mean_execution_seconds)} s</strong></div><div class="split-row"><span>Cache hit rate</span><strong>${fmt((state.metrics.artifact_cache_hit_rate||0)*100)}%</strong></div></div></div></div>`}
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function time(v){return v?new Date(v).toLocaleTimeString():'-'}
function toast(v){const t=$('#toast');t.textContent=v;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),2600)}
const TITLES={overview:'Overview',submit:'Submit workload',batches:'Simulation batches',tasks:'Task monitor',scheduler:'Scheduling decisions',compare:'Compare schedulers',workers:'Workers',licenses:'Licenses',artifacts:'Artifacts',logs:'Execution logs',benchmarks:'Benchmarks',settings:'System settings'};
function setPage(page){
 state.page=page;document.querySelectorAll('.nav-item').forEach(n=>n.classList.toggle('active',n.dataset.page===page));
 $('#page-title').textContent=TITLES[page]||page;
 const renderers={overview,submit:submitPage,batches,tasks,scheduler,compare,workers,licenses,artifacts,logs,benchmarks,settings};
 $('#content').innerHTML=renderers[page]?renderers[page]():'<div class="card empty">Page unavailable</div>';
 if(page==='submit'){ $('#pruning').onchange=e=>$('#threshold-field').hidden=!e.target.checked; $('#submit-form').onsubmit=submitForm;}
 if(page==='compare')$('#demo-run').onclick=runComparisonDemo;
}
// Called after every data refresh. (The original dashboard called render() but never defined it,
// so the page never updated and the header wrongly said "Backend unavailable".)
function render(){
 if(state.page==='submit'||state.page==='benchmarks')return; // never wipe a form or benchmark output
 if(state.page==='compare'){const el=$('#compare-results');if(el)el.innerHTML=compareResults();return}
 if(state.page==='tasks'){const el=$('#tasks-table');if(el){el.innerHTML=tasksTable();return}}
 setPage(state.page);
}
document.querySelectorAll('.nav-item').forEach(n=>n.onclick=()=>setPage(n.dataset.page));
setInterval(()=>{$('#clock').textContent=new Date().toLocaleTimeString()},1000);
setInterval(refresh,2000);refresh();setPage('overview');
