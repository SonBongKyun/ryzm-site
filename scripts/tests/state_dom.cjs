// Minimal DOM for the actual scripts. No resource loader, browser or real clock.
// Wire page-specific selectors explicitly, walk the tree for simple selectors.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

class Element {
  constructor(tag = 'div', cls = '') {
    this.tag = tag;
    this.className = cls;
    this.attrs = {};
    this.dataset = {};
    this.children = [];
    this.events = {};
    this.selectors = {};
    this.style = {setProperty() {}};
    this.classList = {
      contains: key => this.className.split(' ').includes(key),
      toggle: (key, on) => {
        const words = new Set(this.className.split(' ').filter(Boolean));
        if (on) words.add(key); else words.delete(key);
        this.className = [...words].join(' ');
      },
      add: key => this.classList.toggle(key, true),
      remove: key => this.classList.toggle(key, false),
    };
  }
  setAttribute(k,v) {
    if (k === 'class') this.className = v;
    this.attrs[k] = String(v);
  }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  get childElementCount() { return this.children.length; }
  get textContent() { return (this.text || '') + this.children.map(x => x.textContent).join(''); }
  set textContent(value) { this.text = value; this.children = []; }
  addEventListener(type, fn) { (this.events[type] ??= []).push(fn); }
  removeEventListener(type, fn) { this.events[type] = this.events[type].filter(f => f !== fn); }
  fire(type, props = {}) { for (const f of this.events[type] || []) f({target:this, ...props}); }
  focus() { this.fire('focus'); }
  getBoundingClientRect() { return {width:0}; }
  remove() {
    if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(c => c !== this);
    this.parentNode = null;
  }
  appendChild(node) {
    if (node.tag === 'fragment') return this.append(...node.children);
    if (typeof node === 'string') node = Object.assign(new Element('text'), {text:node});
    node.remove();
    this.children.push(node);
    node.parentNode = this;
    return node;
  }
  append(...nodes) { for (const node of nodes) this.appendChild(node); }
  after(node) {
    node.remove();
    node.parentNode = this.parentNode;
    const siblings = this.parentNode.children;
    siblings.splice(siblings.indexOf(this) + 1, 0, node);
  }
  querySelectorAll(s) {
    if (this.selectors[s]) return this.selectors[s];
    const found = [];
    for (const c of this.children) {
      if (s.startsWith('.') ? c.classList.contains(s.slice(1)) : c.tag === s) found.push(c);
      found.push(...c.querySelectorAll(s));
    }
    return found;
  }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
}

function page() {
  const doc = new Element('document'), ids = {}, requests = [], timers = new Map(), frames = new Map();
  const storage = new Map(), observers = [], media = new Element();
  let tick = 0, serial = 0;
  Object.assign(doc, {
    documentElement: new Element('html'),
    getElementById: k => ids[k] || null,
    createElement: tag => new Element(tag),
    createElementNS: (_, tag) => new Element(tag),
    createDocumentFragment: () => new Element('fragment'),
    createTextNode: text => Object.assign(new Element('text'), {text}),
  });
  const win = Object.assign(new Element('window'), {
    document: doc, AbortController, innerWidth: 1024, matchMedia: () => media,
    location: {hash:'', pathname:'/', search:''},
    history: {replaceState(_, __, url) { win.url = url; }},
    localStorage: {getItem: k => storage.get(k), setItem: (k,v) => storage.set(k,v)},
    performance: {now: () => tick},
    getComputedStyle: () => ({getPropertyValue: () => ''}),
    setTimeout(fn, ms) { timers.set(++serial, {fn, ms}); return serial; },
    clearTimeout(id) { timers.delete(id); },
    requestAnimationFrame(fn) { frames.set(++serial,fn); return serial; },
    cancelAnimationFrame(id) { frames.delete(id); },
    MutationObserver: class {
      constructor(fn) { this.notify = fn; observers.push(this); }
      observe(el) { this.el = el; }
      disconnect() { this.closed = true; }
    },
    fetch(url, opts) {
      // Deliberately allow replies after abort, even while reading the body.
      return new Promise((resolve,reject) => requests.push({url, opts, reject, resolve,
        reply: (data, ok = true) => resolve({ok, json: () => data, text: () => data})}));
    },
  });
  win.window = win;
  const context = vm.createContext(win);
  return {doc, ids, win, requests, timers, storage, media, observers,
    add(...names) { for (const name of names) ids[name] = doc.appendChild(new Element()); },
    run(file) {
      let code = fs.readFileSync(path.join(__dirname, '../..', file), 'utf8');
      if (file.endsWith('.html')) {
        code = [...code.matchAll(/<script>([\s\S]*?)<\/script>/g)].find(m => m[1].includes('s-q'))[1];
      }
      vm.runInContext(code,context,{filename:file});
    },
    expire(ms) {
      for (const [id,t] of [...timers]) if (t.ms === ms && timers.delete(id)) t.fn();
    },
    frame() {
      tick += 32;
      for (const [id,fn] of [...frames]) if (frames.delete(id)) fn(tick);
    },
  };
}

module.exports = {page, Element, flush: () => new Promise(resolve => setImmediate(resolve))};
