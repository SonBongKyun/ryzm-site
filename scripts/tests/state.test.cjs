const test = require('node:test');
const assert = require('node:assert/strict');
const {page, Element, flush} = require('./state_dom.cjs');

const stateKey = 'ryzm.state.v3', historyKey = 'ryzm.hist.v3';
const point = {x: 4, y: 7};
const snapshot = () => ({
  as_of: 'Dec 1', compass: {...point}, regime: {label:'Real'},
  quadrants: ['selective_growth','stagflation_defense','safe_haven','liquidity_rally']
    .map(id => ({id, label:id, read:[]})),
  scenarios: [{id:'current', label:'Now', ...point}, {id:'other', label:'Other', x:30, y:25}],
  bubble_map: {bubbles:['a','b'].map(id => ({id, label:id, flow:1, priced_in:40,
    disagreement:12, concentration:15}))},
});
function board() {
  const p = page();
  p.add('cockpit','cockpit-error','scenario-pills','sl-rates','sl-liq','ck-reset',
    'data-stamp','ck-mode','ro-rates','ro-liq','proof-regime','bubble-svg','compass-svg');
  p.ids['cockpit-error'].hidden = true;
  Object.defineProperty(p.doc.selectors,'#scenario-pills button',{get:() => p.ids['scenario-pills'].children});
  p.run('assets/js/dashboard.js');
  const req = name => p.requests.find(r => r.url.includes(name));
  return {...p, hist:req('snapshot_history'), state:req('dashboard_state')};
}
function ready(p, expected = true) {
  assert.equal(p.ids.cockpit.classList.contains('is-ready'), expected);
  assert.equal(p.ids.cockpit.classList.contains('is-error'), !expected);
  assert.equal(p.ids['cockpit-error'].hidden, expected);
}
async function live() {
  const p = board();
  p.state.reply(snapshot()); p.hist.reject();
  await flush(); ready(p);
  return p;
}

test('bad network payload cannot replace last good state', async () => {
  for (const bad of [null, {}, {...snapshot(), scenarios:[]}, {...snapshot(), compass:{x:'4',y:7}},
    {...snapshot(), bubble_map:{bubbles:[{id:'a'}]}}, {...snapshot(), quadrants:[null]}]) {
    const p = board(), saved = JSON.stringify(snapshot());
    p.storage.set(stateKey,saved);
    p.state.reply(bad); p.hist.reject(); await flush();
    assert.equal(p.storage.get(stateKey),saved);
    ready(p);
    assert.match(p.ids['data-stamp'].textContent,/cached copy/);
  }
});
test('unreadable or invalid cached state fails closed', async () => {
  for (const s of ['{','null','{}','{"scenarios":[]}']) {
    const p = board();
    p.storage.set(stateKey,s);
    p.state.reject(); p.hist.reject(); await flush(); ready(p,false);
  }
});
test('storage denial does not stop fresh data', async () => {
  const p = board();
  p.win.localStorage.getItem = p.win.localStorage.setItem = () => { throw Error('denied'); };
  p.hist.reject(); p.state.reply(snapshot()); await flush(); ready(p);
});
test('malformed optional history cannot disable a valid dial or poison cache', async () => {
  for (const bad of [{series:[null]}, {series:[{available:true,history:[{date:1}]}]}]) {
    const p = board();
    p.hist.reply(bad); p.state.reply(snapshot()); await flush(); ready(p);
    assert.equal(p.storage.has(historyKey),false);
  }
});
test('hung history or state settles once, late body cannot overwrite cache', async () => {
  for (const hung of ['state','hist']) {
    const p = board(), saved = JSON.stringify(snapshot());
    p.storage.set(stateKey,saved);
    let finish;
    p[hung].reply(new Promise(resolve => { finish = resolve; }));
    if (hung === 'state') p.hist.reject(); else p.state.reply(snapshot());
    await flush(); p.expire(10000); await flush(); ready(p);
    finish(hung === 'state' ? {...snapshot(), as_of:'late'} : {series:[]});
    await flush(); ready(p);
    assert.equal(p.storage.get(stateKey),saved);
    assert.equal(p.storage.has(historyKey),false);
  }
});
test('no history uses the snapshot date, not an unrelated ticker stamp', async () => {
  const p = board();
  p.doc.selectors['.ticker-stamp'] = [Object.assign(new Element(), {text:'Prices updated Dec 9'})];
  p.hist.reject(); p.state.reply(snapshot()); await flush(); ready(p);
  assert.doesNotMatch(p.ids['data-stamp'].textContent,/Dec 9/);
});
test('reset must never label intermediate simulated values as current', async () => {
  const p = await live(), ids = p.ids;
  ids['scenario-pills'].children[1].fire('click');
  p.frame(); p.expire(350);
  assert.equal(ids['ck-mode'].textContent,'Simulation mode');
  ids['ck-reset'].fire('click'); p.frame();
  assert.equal(ids['ck-mode'].textContent,'Current reading');
  assert.equal(ids['ro-rates'].textContent,'+7.0');
  assert.equal(ids['proof-regime'].textContent,'Real');
});
test('latest slider input survives startup and reduced motion change', async () => {
  const p = await live();
  p.ids['sl-rates'].value = 31; p.ids['sl-rates'].fire('input');
  p.expire(350); p.media.fire('change',{matches:true});
  assert.equal(p.ids['ro-rates'].textContent,'+31.0');
  assert.equal(p.ids['ck-mode'].textContent,'Simulation mode');
});
test('switching tooltip owner clears old focus, touch timer and stale leave', async () => {
  const p = await live(), [a,b] = p.doc.querySelectorAll('.bm-b');
  a.fire('pointerdown',{pointerType:'touch'}); a.fire('click'); b.fire('mouseenter');
  assert.equal(a.getAttribute('aria-describedby'),null);
  a.fire('blur'); p.expire(3600);
  assert.equal(b.getAttribute('aria-describedby'),'bm-tip');
  assert.ok(b.parentNode.classList.contains('has-hover'));
  b.fire('keydown',{key:'Escape'});
  assert.equal(b.getAttribute('aria-describedby'),null);
});
test('resize coalesces redraws and clears old tap timer', async () => {
  const p = await live(), a = p.doc.querySelector('.bm-b');
  a.fire('pointerdown',{pointerType:'touch'}); a.fire('click');
  for (const w of [350,380,400]) { p.win.innerWidth = w; p.win.fire('resize'); }
  assert.equal([...p.timers.values()].filter(t => t.ms === 120).length,1);
  p.expire(120);
  assert.equal(p.doc.querySelectorAll('.bm-tip').length,1);
  assert.equal([...p.timers.values()].some(t => t.ms === 3600),false);
});

function rail() {
  const p = page();
  p.add('markets');
  p.run('assets/js/rail.js');
  return p;
}
test('widget: first terminal event wins in all six permutations', () => {
  for (const order of ['set','ste','ets','est','tse','tes']) {
    const p = rail(), o = p.observers[0], script = o.el.querySelector('script');
    const section = o.el.parentNode, status = section.querySelector('.mkr-status');
    for (const event of order) {
      if (event === 's') { o.el.append(new Element('iframe')); if (!o.closed) o.notify(); }
      if (event === 'e') script.fire('error');
      if (event === 't') p.expire(10000);
    }
    assert.equal(!!status.hidden,order[0] === 's',order);
    assert.equal(!!section.querySelector('iframe'),order[0] === 's',order);
    assert.equal(section.classList.contains('mkr-unavailable'),order[0] !== 's',order);
  }
});
test('toggle quote panel repeatedly, local funding succeeds independently', async () => {
  const p = rail(), q = p.doc.querySelector('details');
  for (const open of [false,true,false]) { q.open = open; q.fire('toggle'); }
  p.expire(10000);
  p.requests[0].reply({items:{US2Y:{display:'1%',date:'2026-01-01'}}}); await flush();
  assert.equal(p.observers.length,2);
  assert.equal(p.doc.querySelectorAll('.mkr-rate').length,1);
  assert.equal(p.doc.querySelector('.mkr-funding').hidden,false);
});

function feed() {
  const p = page(), list = new Element(), link = new Element('a');
  const filters = ['All','FX'].map(cat => Object.assign(new Element('button'),{dataset:{cat}}));
  link.href = '/updates/';
  Object.assign(p.doc.selectors, {'#feed .feed':[list], '[data-feed-link]':[link], '#feed .filter-btn':filters});
  p.add('feed-status');
  p.win.DOMParser = class {
    parseFromString(cats) {
      return {querySelectorAll: () => cats.map(cat => Object.assign(new Element('article','card'),{dataset:{cat}}))};
    }
  };
  p.win.location.hash = '#feed';
  p.run('assets/js/refresh.js');
  return {...p, list, filters, status:p.ids['feed-status']};
}
test('feed failure, empty body, retry bursts and hash changes commit one filtered list', async () => {
  const p = feed();
  for (const fail of [r => r.reject(),r => r.reply([],false),r => r.reply([])]) {
    fail(p.requests.at(-1)); await flush();
    const retry = p.status.querySelector('button'), count = p.requests.length;
    for (let i=0; i<10; i++) { retry.fire('click'); p.win.fire('hashchange'); }
    assert.equal(p.requests.length,count+1);
  }
  p.filters[1].fire('click');
  p.win.location.hash = ''; p.requests.at(-1).reply(['FX','Rates']); await flush();
  p.win.location.hash = '#feed'; p.win.fire('hashchange');
  assert.equal(p.requests.length,4);
  assert.deepEqual(p.list.children.map(c => c.classList.contains('is-hidden')),[false,true]);
  assert.ok(p.status.hidden);
});
test('feed body timeout allows retry, late result is discarded', async () => {
  const p = feed();
  let finish;
  p.requests[0].reply(new Promise(resolve => { finish = resolve; }));
  await flush(); p.expire(10000); await flush();
  const retry = p.status.querySelector('button');
  assert.ok(retry); retry.fire('click');
  p.requests[1].reply(['FX']); await flush();
  finish(['Rates']); await flush();
  assert.deepEqual(p.list.children.map(c => c.dataset.cat),['FX']);
  assert.ok(p.status.hidden);
});

function embeds() {
  const p = page();
  const boxes = ['regime-dial','priced-in-map'].map(kind => {
    const box = new Element();
    box.setAttribute('data-embed',kind);
    for (const field of ['stamp',kind]) {
      const node = box.appendChild(new Element());
      node.textContent = 'build';
      box.selectors['[data-be-now="'+field+'"]'] = [node];
    }
    box.appendChild(new Element()).textContent = 'kept picture';
    return box;
  });
  p.doc.selectors['.brief-embed[data-embed]'] = boxes;
  p.run('assets/js/brief-embeds.js');
  return {boxes, req:p.requests[0]};
}
test('briefs keep the built live line on invalid live fields, HTTP or network failure', async () => {
  for (const fail of [r => r.reject(), r => r.reply({},false), r => r.reply({as_of:'new'}),
    r => r.reply({as_of:'new', compass:point, regime:{label:''},
      bubble_map:{bubbles:[{label:'A',tension:'bad'}]}})]) {
    const {boxes,req} = embeds(), before = boxes.map(b => b.textContent);
    fail(req); await flush(); assert.deepEqual(boxes.map(b => b.textContent),before);
  }
});
test('only the live line of a brief follows the dashboard', async () => {
  const {boxes,req} = embeds();
  req.reply({as_of:'new', compass:point, regime:{label:'New',drivers:[]},
    bubble_map:{bubbles:[{id:'krw',label:'A',tension:1,metric_value:'1,347.00',published_at:'2026-12-19',source_url:'https://finance.yahoo.com/quote/KRW%3DX/'},{label:'B',tension:9}]}});
  await flush();
  assert.match(boxes[0].textContent,/new.*New, rate pressure \+7\.0.*kept picture/);
  assert.match(boxes[1].textContent,/new.*USD\/KRW 1,347\.00 \(Dec 19, weekend quote\)\. Highest tension: B \(9\), A \(1\)\..*kept picture/);
});

test('a brief never calls a kept old value live', async () => {
  const {boxes,req} = embeds();
  req.reply({as_of:'new', compass:Object.assign({},point,{stale:true}), regime:{label:'New',drivers:[]},
    bubble_map:{bubbles:[{id:'krw',label:'A',tension:90,stale:true,metric_value:'1,347.00',published_at:'2026-12-19'},{label:'B',tension:54.5}]}});
  await flush();
  assert.match(boxes[0].textContent,/waiting for new data\. Last complete reading: New/);
  assert.match(boxes[1].textContent,/new.*Highest tension: B \(55\)\./);
  assert.doesNotMatch(boxes[1].textContent,/1,347/);
  const all = embeds();
  all.req.reply({as_of:'new', compass:point, regime:{label:'New'}, bubble_map:{bubbles:[{label:'B',tension:5,stale:true}]}});
  await flush();
  assert.match(all.boxes[1].textContent,/waiting for new data\./);
});

const item = {kind:'Brief', title:'Market brief', date:'2026-01-01', date_label:'Jan 1', url:'/briefs/a/'};
function search(query = '') {
  const p = page();
  p.add('s-q','s-count','s-list');
  p.win.location.search = query; p.win.location.pathname = '/search/';
  const q = p.ids['s-q'];
  q.form = new Element('form');
  const pills = ['All','Brief','Article'].map(k => {
    const b = new Element('button'); b.setAttribute('data-kind',k);
    b.setAttribute('aria-pressed',String(k === 'All')); return b;
  });
  p.doc.selectors['#s-pills .pill'] = pills;
  p.run('search/index.html');
  return {...p, q, pills, req:p.requests[0], count:p.ids['s-count'], list:p.ids['s-list']};
}
test('search typing before load retains pending status and newest filters', async () => {
  const p = search('?q=other');
  p.q.value = 'market'; p.q.fire('input'); p.pills[1].fire('click');
  assert.match(p.count.textContent,/Loading/);
  p.req.reply({items:[item]}); await flush();
  assert.equal(p.count.textContent,'1 result');
  assert.equal(p.win.url,'/search/?q=market&type=Brief');
});
test('search errors survive typing and filtering, including HTTP errors with JSON bodies', async () => {
  for (const fail of [r => r.reject(),r => r.reply({items:[]},false),r => r.reply({}),r => r.reply({items:[{}]})]) {
    const p = search();
    fail(p.req); await flush(); p.q.fire('input'); p.pills[2].fire('click');
    assert.match(p.count.textContent,/could not load/);
  }
});
test('unknown or broken URL parameters fall back to one active All filter', async () => {
  for (const query of ['?type=Lost&q=%ZZ','?type=%ZZ','?q=market+brief&type=lost']) {
    const p = search(query);
    p.req.reply({items:[item]}); await flush();
    assert.deepEqual(p.pills.map(b => b.getAttribute('aria-pressed')),['true','false','false']);
    assert.match(p.count.textContent,/^1 /);
  }
});
test('Enter in search keeps the active filter and repeated terms preserve text', async () => {
  const p = search('?type=Brief&q=mark+mark');
  p.req.reply({items:[item]}); await flush();
  let stopped = false;
  p.q.form.fire('submit',{preventDefault(){stopped = true;}});
  assert.ok(stopped); assert.match(p.win.url,/type=Brief/);
  assert.match(p.list.innerHTML,/<h2><mark>Mark<\/mark>et brief<\/h2>/);
});
test('search timeout stays failed after late success', async () => {
  const p = search(); p.expire(10000); await flush();
  p.req.reply({items:[item]}); await flush();
  assert.match(p.count.textContent,/could not load/);
  assert.ok(!p.list.innerHTML);
});

test('five headlines get an expand control after narrowing the viewport', () => {
  const p = page(); p.add('breaking','breaking-more');
  p.ids.breaking.selectors['.breaking-list > li'] = Array(5).fill(null);
  p.run('assets/js/refresh.js');
  assert.equal(p.ids['breaking-more'].hidden,true);
  p.media.matches = true; p.media.fire('change');
  assert.equal(p.ids['breaking-more'].hidden,false);
  p.ids['breaking-more'].fire('click');
  assert.ok(p.ids.breaking.classList.contains('expanded'));
});
test('December ticker on January history uses the last December session', async () => {
  const p = board();
  const series = ['US2Y','US10Y','DXY'].map(key => {
    const history = Array.from({length:21},(_,i) => ({date:'2025-12-'+(i+11),value:10}));
    history.push({date:'2026-01-02',value:10});
    history[1].value = 1;
    return {key,available:true,history};
  });
  p.doc.selectors['.ticker-inner .ticker-item'] = series.map(s => {
    const row = new Element();
    row.append(Object.assign(new Element('strong'),{text:s.key}),Object.assign(new Element('em'),{text:'Dec 31'}));
    row.childNodes = [{nodeType:3,textContent:'10'}];
    return row;
  });
  p.hist.reply({series}); p.state.reply(snapshot()); await flush(); ready(p);
  assert.equal(p.ids['ro-rates'].textContent,'0.0');
  assert.equal(p.ids['ro-liq'].textContent,'0.0');
});
test('failed funding fetch leaves both quote embeds independent', async () => {
  const p = rail();
  p.requests[0].reject(); await flush();
  assert.equal(p.doc.querySelector('.mkr-funding').hidden,true);
  assert.equal(p.doc.querySelectorAll('.mkr-widget').length,2);
});
test('history API denial does not turn a loaded index into a failed fetch', async () => {
  const p = search('?q=brief');
  p.win.history.replaceState = () => { throw Error('denied'); };
  p.req.reply({items:[item]}); await flush();
  assert.equal(p.count.textContent,'1 result');
});

test('dashboard order matrix: state, optional history and viewport settle once', async () => {
  for (const order of ['shv','svh','hsv','hvs','vsh','vhs']) {
    for (const mode of ['live','cached','missing']) {
      const p = page();
      p.add('cockpit','breaking','cockpit-error','scenario-pills','data-stamp');
      p.ids['cockpit-error'].hidden = true;
      let show;
      p.win.IntersectionObserver = class {
        constructor(fn) { show = () => fn([{isIntersecting:true}]); }
        observe() {}
        disconnect() {}
      };
      if (mode === 'cached') p.storage.set(stateKey,JSON.stringify(snapshot()));
      p.run('assets/js/dashboard.js');
      for (const event of order) {
        if (event === 's') mode === 'live' ? p.requests[1].reply(snapshot()) : p.requests[1].reject();
        if (event === 'h') p.requests[0].reject();
        if (event === 'v') { show(); show(); }
        await flush();
      }
      ready(p,mode !== 'missing');
      assert.equal(p.ids['scenario-pills'].childElementCount,mode === 'missing' ? 0 : 2);
    }
  }
});

test('cached history cannot redate the published point or replace fresh state', async () => {
  const p = board();
  const series = ['US2Y','US10Y','DXY'].map(key => ({key,available:true,
    history:Array.from({length:21},(_,i) => ({date:'2025-01-'+String(i+1).padStart(2,'0'),value:1}))}));
  p.doc.selectors['.ticker-inner .ticker-item'] = series.map(s => {
    const row = new Element();
    row.append(Object.assign(new Element('strong'),{text:s.key}),Object.assign(new Element('em'),{text:'Jan 21'}));
    row.childNodes = [{nodeType:3,textContent:'10'}];
    return row;
  });
  p.storage.set(historyKey,JSON.stringify({series}));
  p.doc.selectors['.ticker-stamp'] = [Object.assign(new Element(),{text:'Prices updated Dec 9'})];
  p.hist.reject(); p.state.reply(snapshot()); await flush(); ready(p);
  assert.equal(p.ids['ro-rates'].textContent,'+7.0');
  assert.match(p.ids['data-stamp'].textContent,/Dec 1.*cached copy/);
  assert.doesNotMatch(p.ids['data-stamp'].textContent,/Dec 9/);
});

test('standalone tool without ticker does not replace the published reading with history alone', async () => {
  const p = board();
  const series = ['US2Y','US10Y','DXY'].map(key => ({key,available:true,
    history:Array.from({length:21},(_,i) => ({date:'2025-01-'+String(i+1).padStart(2,'0'),value:1}))}));
  p.hist.reply({series}); p.state.reply(snapshot()); await flush(); ready(p);
  assert.equal(p.ids['ro-rates'].textContent,'+7.0');
  assert.equal(p.ids['ro-liq'].textContent,'+4.0');
});
test('Enter retries a failed index once and preserves typed text', async () => {
  const p = search('?type=Brief');
  p.req.reject(); await flush();
  p.q.value = 'market';
  for (let n=0; n<4; n++) p.q.form.fire('submit',{preventDefault(){}});
  assert.equal(p.requests.length,2);
  p.requests[1].reply({items:[item]}); await flush();
  assert.equal(p.count.textContent,'1 result');
  assert.equal(p.win.url,'/search/?q=market&type=Brief');
});
