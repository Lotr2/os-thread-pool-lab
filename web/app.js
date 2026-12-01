'use strict';
const $ = id => document.getElementById(id);
let connected = false, active = false, samples = [], lastElapsed = -1;
// history: [seconds, completed] pairs for the sliding-window rate.
// lastDone: when the completed count last increased, so the average stops
// counting idle time after the work runs out.
const WINDOW_S = 1;
let history = [[0, 0]], lastDone = {t: 0, n: 0};
function resetRates() { samples = []; lastElapsed = -1; history = [[0, 0]]; lastDone = {t: 0, n: 0}; }
function currentRate(t, n) {
  let ref = history[0];
  for (const h of history) { if (h[0] <= t - WINDOW_S) ref = h; else break; }
  return t > ref[0] ? (n - ref[1]) / (t - ref[0]) : 0;
}
const fileName = n => n < 26 ? String.fromCharCode(65 + n) : String(n + 1);
const fmt = (n, digits = 0) => Number(n || 0).toLocaleString(undefined, {maximumFractionDigits: digits});
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
function message(text = '') { $('feedback').textContent = text; }
async function action(path, data = {}) {
  try {
    const response = await fetch('/api/' + path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
    const result = await response.json();
    if (!response.ok) throw Error(result.error || 'The engine could not complete that action.');
    message(); return true;
  } catch (e) { message(e.message); return false; }
}
function modeHelp() {
  const mode = $('mode').value;
  $('mode-help').textContent = {cv:'Reusable workers · Hoare signal-and-wait',busy:'Repeated predicate checks · no deliberate sleep',poll:'Repeated predicate checks · configurable sleep',thread:'New native thread per request · safety cap 512'}[mode];
  $('workers').disabled = mode === 'thread';
  $('granularity').disabled = ['busy', 'poll'].includes(mode);
  $('poll').disabled = mode !== 'poll';
}
$('mode').addEventListener('change', modeHelp);
$('read').addEventListener('input', () => { $('read-value').textContent = $('read').value + '%'; $('write-value').textContent = 100 - Number($('read').value) + '%'; });
$('config').addEventListener('submit', async e => {
  e.preventDefault(); if (active) return;
  const data = {};
  for (const name of ['mode','granularity','pattern','target','workers','files','requests','rate','read','poll','service','bytes']) {
    data[name] = ['mode','granularity','pattern','target'].includes(name) ? $(name).value : Number($(name).value);
  }
  data.seed = 42;
  $('start').disabled = true;
  if (await action('start', data)) resetRates();
  else $('start').disabled = false;
});
$('stop').addEventListener('click', () => action('stop'));
$('reset').addEventListener('click', async () => { if (await action('reset')) {resetRates(); clearView();} });
async function submit(count) { await action('add', {file:Number($('manual-file').value), write:Number($('manual-op').value), count}); }
$('manual').addEventListener('submit', e => {e.preventDefault();submit(1);});
$('burst').addEventListener('click', () => submit(12));
$('about').addEventListener('click', () => $('monitor-dialog').showModal());
$('close-about').addEventListener('click', () => $('monitor-dialog').close());
function clearView() {
  for (const id of ['completed','throughput','latency','cpu','useful','unnecessary','checks']) $(id).textContent = '—';
  for (const [id, text] of Object.entries({'file-list':'File access appears here when the experiment starts.','worker-list':'Workers have not started.','event-list':'The next event starts with you.'})) $(id).replaceChildren(el(id === 'event-list' ? 'li' : 'p', 'empty', text));
  const tr=el('tr'), td=el('td','empty','No waiters to display.');td.colSpan=3;tr.append(td);$('condition-list').replaceChildren(tr);
  $('chart-line').setAttribute('d','');$('chart-max').textContent='—';$('chart-end').textContent='—';
  $('chart').setAttribute('aria-label','No throughput samples yet');
  $('task-list').replaceChildren(el('p','empty','No requests queued.'));$('queue-total').textContent='0 queued';
  $('chart-description').textContent='A chart will appear from measured engine samples.';
  $('io-mode').textContent='NO RUN';$('io-mode').className='tag';
  $('elapsed').textContent='No run yet';$('thread-count').textContent='0 threads created';$('integrity').textContent='Integrity: awaiting run';$('condition-count').textContent='Predicates live in shared state.';$('handoff').textContent='next_count —';
}
function render(state) {
  active = ['starting','running','draining'].includes(state.status);
  $('settings').disabled = active; $('start').disabled = active || !connected;
  $('stop').disabled = !active || state.status === 'draining';$('reset').disabled = active;
  $('single').disabled = $('burst').disabled = state.status !== 'running';
  $('run-status').textContent = {ready:'Ready',starting:'Starting',running:'Running',draining:'Draining',finished:'Finished',error:'Error'}[state.status] || state.status;
  $('run-status').className = 'status ' + state.status;
  $('run-note').textContent = active ? 'Live telemetry · 100 ms samples' : state.status === 'finished' ? 'Accepted requests drained. Results saved locally.' : 'Start a run to connect the native workers.';
  if (state.message) message(state.message);
  if (!active) modeHelp();
  const m = state.metrics; if (!m) return;
  $('completed').textContent = fmt(m.completed) + ' / ' + fmt(m.accepted);
  $('elapsed').textContent = fmt(m.elapsed_ms / 1000, 1) + ' seconds elapsed';
  const t = m.elapsed_ms / 1000, n = m.completed;
  if (active && t > history.at(-1)[0]) {
    history.push([t, n]);
    while (history.length > 2 && history[1][0] <= t - WINDOW_S) history.shift();
    if (n > lastDone.n) lastDone = {t, n};
  }
  const average = lastDone.t > 0 ? lastDone.n / lastDone.t : m.throughput_rps;
  $('throughput').textContent = fmt(average, 1); $('latency').textContent = fmt(m.latency_p95_ms, 2); $('cpu').textContent = fmt(m.cpu_core_equivalents, 2);
  $('thread-count').textContent = fmt(m.created_threads) + ' created · ' + fmt(m.peak_live_threads) + ' peak live';
  $('io-mode').textContent = m.synthetic_service_ms ? 'SYNTHETIC DELAY + REAL I/O · ' + m.synthetic_service_ms + ' ms' : 'REAL FILE I/O';
  $('io-mode').className = 'tag' + (m.synthetic_service_ms ? ' synthetic' : '');
  $('integrity').textContent = 'Integrity: ' + (m.errors ? m.errors + ' errors' : '0 detected errors') + (m.rejected ? ' · ' + m.rejected + ' rejected' : '');
  const files = state.files || [];
  $('queue-total').textContent = m.mode === 'thread' ? 'No pool queue in this mode' : fmt(state.queue_total ?? 0) + ' queued' + (state.queue_total > 128 ? ' · first 128 shown' : '');
  $('task-list').replaceChildren(...(state.queue?.length ? state.queue.map(t => el('span','access-chip' + (t.write ? ' write' : ''),'#' + t.id + ' · F' + fileName(t.file) + ' · ' + (t.write ? 'WRITE' : 'READ'))) : [el('p','empty','No requests queued.')]));
  const selected = $('manual-file').value;
  if ($('manual-file').options.length !== files.length) {
    $('manual-file').replaceChildren(...files.map(f => {const option = el('option', '', 'File ' + fileName(f.id));option.value=f.id;return option;}));
    if (Number(selected) < files.length) $('manual-file').value=selected;
  }
  $('file-list').replaceChildren(...files.map(f => {
    const row=el('div','file-row'), name=el('div','file-name','File ' + fileName(f.id));name.append(el('small','','file_' + f.id + '.bin'));
    const track=el('div','access-track');
    if (f.writer) track.append(el('span','access-chip write','WRITE · exclusive'));
    else if (f.readers) track.append(el('span','access-chip',f.readers + (f.readers === 1 ? ' reader' : ' readers') + ' active'));
    else track.append(el('span','access-idle','Available'));
    if (f.waiting_writers) track.append(el('span','access-idle',f.waiting_writers + ' writers waiting'));
    const version=el('div','file-version','v' + f.version);version.append(el('small','','verified writes'));
    row.append(name,track,version);return row;
  }));
  const workers = state.workers || [];
  const visible = workers.slice(-128);
  $('worker-list').replaceChildren(...visible.map(w => {
    const cls=['reading','writing'].includes(w.state) ? w.state : w.state.includes('condition') || w.state.includes('check') || w.state.includes('sleep') ? 'wait' : '';
    const card=el('div','worker ' + cls), head=el('div','worker-head','W' + String(w.id).padStart(2,'0'));
    head.append(el('small','',w.task ? '#' + w.task : '—'));
    card.append(head,el('div','worker-state',w.state),el('div','worker-detail',w.file >= 0 ? 'File ' + fileName(w.file) : 'No file reserved'));return card;
  }));
  if (m.created_threads > workers.length) $('worker-list').prepend(el('p','empty','Showing the latest 128 of ' + m.created_threads + ' request threads.'));
  const blocking = ['cv','thread'].includes(m.mode);
  $('condition-count').textContent = blocking ? m.logical_conditions + ' conditions · ' + m.base_semaphores + ' base semaphores + up to ' + m.peak_waiter_gate_semaphores + ' waiter gates' : 'No condition waits in this mode.';
  $('handoff').textContent = 'next_count ' + (state.monitor?.next_count ?? '—');
  $('condition-list').replaceChildren(...(state.conditions || []).filter(() => blocking).map(c => {const tr=el('tr');tr.append(el('td','',c.name),el('td','',c.count),el('td','',c.ids.map(x => 'W' + x.worker + (x.request ? '/#' + x.request : '')).join(', ') || '—'));return tr;}));
  $('useful').textContent=fmt(m.useful_wakes);$('unnecessary').textContent=fmt(m.unnecessary_wakes);$('checks').textContent=fmt(m.failed_checks);
  if (state.events?.length) $('event-list').replaceChildren(...state.events.slice().reverse().map(t => el('li','',t)));
  if (m.elapsed_ms > lastElapsed && active) {
    samples.push([t,currentRate(t,n)]);samples=samples.slice(-300);lastElapsed=m.elapsed_ms;
    const max=Math.max(1,...samples.map(s=>s[1])), end=Math.max(1,samples.at(-1)[0]), begin=samples[0][0];
    $('chart-line').setAttribute('d',samples.map((s,i)=>(i?'L':'M')+(40+(s[0]-begin)/Math.max(.1,end-begin)*445).toFixed(1)+','+(125-s[1]/max*110).toFixed(1)).join(' '));
    $('chart-max').textContent=fmt(max);$('chart-end').textContent=fmt(end,1)+' s';
    const description=fmt(samples.at(-1)[1],1)+' requests completed per second over the last '+WINDOW_S+' s, at '+fmt(end,1)+' seconds. '+samples.length+' sampled observations.';
    $('chart').setAttribute('aria-label',description);$('chart-description').textContent=description;
  }
}
async function poll() {
  try {const response=await fetch('/api/state',{cache:'no-store'});if(!response.ok)throw Error('Engine unavailable');const state=await response.json();connected=true;$('connection').textContent='Native bridge connected';render(state);}
  catch {connected=false;$('connection').textContent='Engine disconnected';$('start').disabled=true;$('single').disabled=$('burst').disabled=true;message('Start the local bridge with python server.py, then reload this page.');}
  setTimeout(poll,250);
}
modeHelp();poll();
