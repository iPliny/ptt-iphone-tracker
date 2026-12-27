const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const common = require('../site/common.js');
const watchlist = require('../site/watchlist.js');
const model = 'iPhone 18 Pro';
const base = 'https://macshop.example.test/';

function dataset() {
  const listings = Array.from({ length: 24 }, (_, i) => ({
    model, storage: i % 2 ? '512GB' : '256GB', price: 30000 + i * 100,
    status: i < 18 ? '在售' : '已售出', color: '', url: 'https://www.ptt.cc/item/' + i,
    post_time: '2026-10-15 10:00:00', notes: '',
  }));
  return { listings, models: [], model_totals: [{ model, listed: 24, active: 18, sold: 6 }],
    events: [], apple: {}, colors: [], last_checked: '2026-10-16 00:23:20' };
}

test('價格分布圖不畫開始追蹤前的舊文，只有舊文時仍畫', async () => {
  const data = dataset();
  data.listings.push({ ...data.listings[0], price: 31000, status: '已售出', url: 'https://www.ptt.cc/item/old', post_time: '2026-03-26 18:16:25' });
  const count = (p) => p.element('#chart').innerHTML.split('<circle').length - 1;
  assert.equal(count(await page({ data })), 24);
  for (const [day, shown] of [['2026-09-23', 24], ['2026-09-24', 25]]) {
    data.listings.at(-1).post_time = day + ' 23:59:59';
    assert.equal(count(await page({ data })), shown);
  }
  data.listings.at(-1).post_time = '2026-03-26 18:16:25';
  data.listings = data.listings.slice(-1);
  assert.equal(count(await page({ data })), 1);
});

async function page({ staticPage = true, search = '', data = dataset(), fail = false, saved = new Map(), robots } = {}) {
  const elements = new Map();
  const head = [];
  function createElement(tag) {
    return { tag, remove() {
      const index = head.indexOf(this);
      if (index !== -1) head.splice(index, 1);
    } };
  }
  const appendChild = node => head.push(node);
  if (staticPage) appendChild(Object.assign(createElement('link'), { rel: 'canonical', href: base + common.modelPageUrl(model) }));
  appendChild(Object.assign(createElement('meta'), { property: 'og:url', content: '' }));
  appendChild(Object.assign(createElement('meta'), { property: 'og:title', content: '' }));
  if (robots !== undefined) appendChild(Object.assign(createElement('meta'), { name: 'robots', content: robots }));
  const history = [], requests = [];
  function element(selector) {
    if (selector === 'meta[name="site-url"]') return { content: base };
    const headSelector = /^(link|meta)\[(rel|name|property)="([^"]+)"\]$/.exec(selector);
    if (headSelector) {
      const [, tag, attr, value] = headSelector;
      return head.find(node => node.tag === tag && node[attr] === value) || null;
    }
    if (!elements.has(selector)) elements.set(selector, {
      hidden: false, value: selector === '#sort-f' ? 'time' : '',
      textContent: selector === '#updated' ? '最後回訪 snapshot' : '',
      innerHTML: 'snapshot', listeners: {}, attributes: {},
      addEventListener(name, fn) { this.listeners[name] = fn; },
      setAttribute(name, value) { this.attributes[name] = value; },
    });
    return elements.get(selector);
  }
  const document = {
    title: staticPage ? model + ' 預先產生的標題' : '', body: { dataset: staticPage ? { model } : {} },
    querySelector: element, createElement, head: { appendChild },
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../site/model.js'), 'utf8'), {
    document, location: { search, pathname: staticPage ? '/models/iphone-18-pro' : '/model.html' },
    history: { replaceState: (...args) => history.push(args[2]) }, URLSearchParams,
    PttCommon: common, PttWatchlist: watchlist,
    window: { addEventListener() {}, localStorage: {
      getItem: k => saved.get(k) || null, setItem: (k, v) => saved.set(k, v), removeItem: k => saved.delete(k),
    } },
    fetch: async url => { requests.push(url); if (fail) throw Error('offline'); return { ok: true, json: async () => data }; },
    setTimeout: () => 1, clearTimeout() {},
  });
  await new Promise(resolve => setImmediate(resolve));
  return { document, element, head, history, requests, saved,
    choose(storage) { element('#storage-tabs').listeners.click({ target: { closest: () => ({ dataset: { storage } }) } }); } };
}

function assertCapacityMetadata(view) {
  assert.equal(view.element('meta[name="robots"]').content, 'noindex,follow');
  assert.equal(view.element('link[rel="canonical"]'), null);
  assert.equal(view.element('meta[property="og:url"]'), null);
}

function assertModelMetadata(view) {
  const canonical = view.element('link[rel="canonical"]');
  assert.equal(canonical.href, base + 'models/iphone-18-pro');
  assert.equal(view.element('meta[property="og:url"]').content, canonical.href);
  assert.equal(view.element('meta[name="robots"]'), null);
}

test('靜態容量頁設為 noindex，切回全部容量時恢復 canonical', async () => {
  const view = await page({ search: '?m=other&s=256GB&utm_source=test' });
  assert.deepEqual(view.requests, ['../models/iphone-18-pro.json']);
  assertCapacityMetadata(view);
  assert.equal(view.document.title, model + ' 預先產生的標題');
  assert.equal(view.element('#model-name').textContent, model);
  assert.match(view.element('#list-title').textContent, /256GB的文章（12）/);
  view.choose('512GB');
  assert.equal(view.history.at(-1), '/models/iphone-18-pro?s=512GB');
  assertCapacityMetadata(view);
  view.choose('*');
  assert.equal(view.history.at(-1), '/models/iphone-18-pro');
  assertModelMetadata(view);
  view.choose('256GB');
  assertCapacityMetadata(view);
});

test('靜態與舊入口沒有 s 時皆保留 canonical，且未設定 noindex', async () => {
  for (const staticPage of [true, false]) {
    const view = await page({ staticPage, search: '?m=iPhone+18+Pro&utm_source=test' });
    assertModelMetadata(view);
  }
});

test('空白 s 仍設為 noindex，並更新既有 robots 標籤', async () => {
  const view = await page({ search: '?s=', robots: 'index,follow' });
  assertCapacityMetadata(view);
  assert.equal(view.head.filter(node => node.name === 'robots').length, 1);
  view.choose('*');
  assert.equal(view.element('meta[name="robots"]').content, 'index,follow');
});

test('原 model.html 容量頁保留容量網址與篩選行為，並設為 noindex', async () => {
  const view = await page({ staticPage: false, search: '?m=iPhone+18+Pro&s=256GB' });
  assert.deepEqual(view.requests, ['models/iphone-18-pro.json']);
  assertCapacityMetadata(view);
  assert.equal(view.element('meta[property="og:title"]').content, view.document.title);
  view.choose('512GB');
  assert.equal(view.history.at(-1), 'model.html?m=iPhone+18+Pro&s=512GB');
  assert.match(view.element('#list-title').textContent, /512GB的文章/);
});

test('靜態與舊入口都保留狀態篩選、價格排序及更多文章', async () => {
  for (const staticPage of [true, false]) {
    const view = await page({ staticPage, search: '?m=iPhone+18+Pro' });
    assert.match(view.element('#more').textContent, /還有 14 篇/);
    view.element('#more').listeners.click();
    assert.match(view.element('#more').textContent, /還有 4 篇/);
    view.element('#status-f').value = '已售出';
    view.element('#status-f').listeners.change();
    assert.match(view.element('#list-title').textContent, /文章（6）/);
    assert.equal(view.element('#more').hidden, true);
    view.element('#sort-f').value = 'price-desc';
    view.element('#sort-f').listeners.change();
    const html = view.element('#list').innerHTML;
    assert.ok(html.indexOf('/item/23') < html.indexOf('/item/18'));
  }
});

test('新舊入口同機型與容量共用收藏，重新載入可還原', async () => {
  const saved = new Map();
  const current = await page({ search: '?s=256GB', saved });
  current.element('#watch-model').listeners.click();
  assert.equal(current.element('#watch-model').attributes['aria-pressed'], 'true');
  const legacy = await page({ staticPage: false, search: '?m=iPhone+18+Pro&s=256GB', saved });
  assert.equal(legacy.element('#watch-model').attributes['aria-pressed'], 'true');
  legacy.element('#watch-model').listeners.click();
  const reloaded = await page({ search: '?s=256GB', saved });
  assert.equal(reloaded.element('#watch-model').attributes['aria-pressed'], 'false');
});

test('資料請求失敗仍保留靜態內容，舊入口仍明確顯示載入錯誤', async () => {
  const staticView = await page({ fail: true });
  assert.equal(staticView.element('#list').innerHTML, 'snapshot');
  assert.equal(staticView.element('#model-main').hidden, false);
  assert.match(staticView.element('#updated').textContent, /snapshot.*顯示建置時資料/);
  const legacy = await page({ staticPage: false, search: '?m=iPhone+18+Pro', fail: true });
  assert.equal(legacy.element('#updated').textContent, '資料載入失敗（offline）');
});

test('無效容量退回全部容量，機型消失不留下錯誤的靜態內容', async () => {
  const view = await page({ search: '?s=not-real' });
  assert.match(view.element('#list-title').textContent, /全部容量/);
  const data = dataset(); data.listings = []; data.model_totals = [];
  const missing = await page({ data });
  assert.equal(missing.element('#model-main').hidden, true);
  assert.equal(missing.element('#model-missing').hidden, false);
});

test('僅有多品項資料的機型仍可顯示刊登統計，不虛構單支文章', async () => {
  const data = dataset();
  data.listings = [];
  data.model_totals = [{ model, listed: 1, multi: 1, active: 0, sold: 0, median_price: 30000 }];
  const view = await page({ data });
  assert.equal(view.element('#model-main').hidden, false);
  assert.match(view.element('#kpis').innerHTML, /多品項 1/);
  assert.match(view.element('#list-title').textContent, /文章（0）/);
  assert.equal(view.element('#more').hidden, true);
});
