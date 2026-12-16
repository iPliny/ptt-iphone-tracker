const {test}=require('node:test');
const assert=require('node:assert/strict');
const jp=require('../site/kaitori/jp.js');
const at=day=>`2026-10-${String(day).padStart(2,'0')}T09:30:00+09:00`;
const row=(shop,day,price,extra={})=>({shop,model:'iPhone 18 Pro',storage:'256GB',condition:'未開封',carrier:'SIMフリー',color:'',price_jpy:price,observed_at:at(day),since:at(day),source_url:'https://mobile-mix.jp/?category=7',...extra});

test('異常值和兩家邊界：半價、兩倍本身仍可顯示',()=>{
  assert.deepEqual(jp.visiblePrices([200000,210000,90000]),[200000,210000,null]);
  assert.deepEqual(jp.visiblePrices([200000,210000,430000]),[200000,210000,null]);
  assert.deepEqual(jp.visiblePrices([200000,400000,null]),[200000,400000,null]);
  assert.deepEqual(jp.visiblePrices([200000,500000,null]),[null,null,null]);
  assert.deepEqual(jp.visiblePrices([500000,null,null]),[500000,null,null]);
});
test('比較表限未開封SIMフリー主價，價差、最高與色價不收',()=>{
  const latest=[row('mobile-mix',1,212000),row('イオシス',1,192000),row('アメモバ',1,200000),
    row('mobile-mix',1,197000,{color:'グレイシャー'}),row('mobile-mix',1,212000,{color:'バーガンディ'}),
    row('mobile-mix',1,220000,{color:'シルバー',storage:'512GB'}),
    row('イオシス',1,900000,{condition:'中古上限'}),row('アメモバ',1,990000,{carrier:'docomo'})];
  const group=jp.comparison(latest,'iPhone 18 Pro')[0];
  assert.equal(group.highest,212000);assert.equal(group.spread,20000);
  const html=jp.renderComparison({latest,prices:[]},'iPhone 18 Pro');
  assert.match(html,/シルバー 不收/);assert.match(html,/グレイシャー ¥197,000/);
  assert.match(html,/最高/);assert.doesNotMatch(html,/900,000|990,000/);
});
test('異常主價不出現在比較表或色價提示',()=>{
  const latest=[row('mobile-mix',1,430000),row('mobile-mix',1,420000,{color:'シルバー'}),row('イオシス',1,200000),row('アメモバ',1,210000)];
  const html=jp.renderComparison({latest,prices:[]},'iPhone 18 Pro');
  assert.doesNotMatch(html,/430,000|420,000/);assert.match(html,/—/);
});
test('階梯線保留期間前的價格，消失斷線，恢復才重畫',()=>{
  const prices=[row('mobile-mix',1,200000),row('mobile-mix',4,null),row('mobile-mix',6,205000),row('イオシス',2,190000)];
  const timeline=jp.timeline(prices,'iPhone 18 Pro','256GB','7',Date.parse(at(9)));
  assert.equal(timeline.start,Date.parse(at(2)));
  const valuesAt=series=>[2,4,6,9].map(day=>series[timeline.times.indexOf(Date.parse(at(day)))]);
  assert.deepEqual(valuesAt(timeline.series[0]),[200000,null,205000,205000]);
  assert.deepEqual(valuesAt(timeline.series[jp.SHOPS.length]),[200000,190000,205000,null]);
  const path=jp.stepPath([0,1,2,3],[10,null,20,20],x=>x,y=>y);
  assert.equal(path,'M0.00 10.00 H1.00 M2.00 20.00 H3.00 V20.00');
});
test('走勢和最近變動也排除異常價；只顯示最近7天',()=>{
  const prices=[row('mobile-mix',1,200000),row('イオシス',1,210000),row('アメモバ',1,205000),
    row('mobile-mix',2,199000),row('mobile-mix',5,430000),row('mobile-mix',6,199000),row('イオシス',6,208000),
    row('アメモバ',6,null),row('アメモバ',7,207000)];
  const chart=jp.timeline(prices,'iPhone 18 Pro','256GB','all',Date.parse(at(10)));
  assert.equal(chart.series[0][chart.times.indexOf(Date.parse(at(5)))],null);
  const changes=jp.recentChanges(prices,Date.parse(at(10)));
  assert.equal(changes.length,3);
  assert.equal(changes[0].old_price,null);assert.equal(changes[0].new_price,207000);
  assert.ok(changes.every(c=>c.new_price!==430000 && c.old_price!==430000));
});
test('最後一次失敗顯示失敗，保留最後成功時間',()=>{
  const [state]=jp.shopStatuses([{shop:'mobile-mix',run_at:at(1),status:'ok'},{shop:'mobile-mix',run_at:at(2),status:'parse_error'}]);
  assert.equal(state.latest.status,'parse_error');assert.equal(state.success.run_at,at(1));
});
test('單點走勢與日圓、日本時間',()=>{
  const chart=jp.timeline([row('mobile-mix',1,200000)],'iPhone 18 Pro','256GB','all',Date.parse(at(1)));
  assert.match(jp.renderChart(chart,315),/<circle/);assert.doesNotMatch(jp.renderChart(chart,315),/NaN|Infinity/);
  assert.equal(jp.dateTime('2026-10-01T00:30:00Z'),'2026-10-01 09:30');
  assert.equal(jp.money(null),'—');assert.equal(jp.money(245000),'¥245,000');
});
test('來源字串經跳脫，非來源連結不輸出',()=>{
  const latest=[row('mobile-mix',1,200000,{source_url:'javascript:alert(1)',shop_updated:'<script>bad</script>'})];
  assert.doesNotMatch(jp.renderComparison({latest,prices:[]},'iPhone 18 Pro'),/javascript:|<script>/);
});
test('日文版介面文字：同一份程式依語言切換，數字與資料不變',()=>{
  const latest=[row('mobile-mix',1,212000),row('イオシス',1,192000),row('mobile-mix',1,220000,{color:'シルバー',storage:'512GB'}),
    row('mobile-mix',1,197000,{color:'グレイシャー'})];
  const prices=[row('mobile-mix',1,212000,{color:'シルバー'})];
  try {
    jp.setLang('ja');
    const html=jp.renderComparison({latest,prices},'iPhone 18 Pro');
    assert.match(html,/価格差/);assert.match(html,/シルバー 買取不可/);assert.match(html,/¥212,000/);
    assert.doesNotMatch(html,/價差|不收|此價自/);
    assert.equal(jp.dateTime('bad'),'記録なし');
    assert.match(jp.renderChart(jp.timeline([row('mobile-mix',1,200000)],'iPhone 18 Pro','256GB','all',Date.parse(at(1))),315),/基本価格の推移/);
  } finally { jp.setLang('zh'); }
  assert.match(jp.renderComparison({latest,prices},'iPhone 18 Pro'),/價差/);
});

test('快報：只看最新一次成功抓取的主價，取漲最多與跌最多',()=>{
  const prices=[row('mobile-mix',1,200000),row('イオシス',1,190000),row('アメモバ',1,195000),
    row('mobile-mix',1,170000,{model:'iPhone 17 Pro'}),row('イオシス',1,165000,{model:'iPhone 17 Pro'}),
    row('mobile-mix',2,203000),row('イオシス',2,185000),row('アメモバ',2,196000),
    row('mobile-mix',2,175000,{model:'iPhone 17 Pro'}),row('mobile-mix',2,150000,{color:'シルバー'}),
    row('アメモバ',2,168000,{model:'iPhone 17 Pro'})];
  const runs=SHOPS_RUNS(1).concat(SHOPS_RUNS(2));
  const f=jp.flash(prices,runs);
  assert.equal(f.latest_at,at(2));assert.equal(f.at,at(2));
  assert.equal(f.count,4);
  assert.equal(f.up.shop,'mobile-mix');assert.equal(f.up.model,'iPhone 17 Pro');assert.equal(f.up.delta,5000);
  assert.equal(f.down.shop,'イオシス');assert.equal(f.down.delta,-5000);
  jp.setLang('zh');
  const html=jp.renderFlash(f);
  assert.doesNotMatch(html,/最近一次有改價|各店沒有改價|該次共/);
  assert.match(html,/這次共 4 筆改價/);
  assert.match(html,/mobile-mix<\/strong> iPhone 17 Pro 256GB 提價最多 <span class="amount">\+¥5,000/);
  assert.match(html,/イオシス<\/strong> iPhone 18 Pro 256GB 砍價最多 <span class="amount">−¥5,000/);
  jp.setLang('ja');
  assert.match(jp.renderFlash(f),/最大の値上げ/);
  assert.doesNotMatch(jp.renderFlash(f),/直近で価格変更があった取得|その取得で/);
  jp.setLang('zh');
});
test('快報：最新一次沒有改價或尚無抓取',()=>{
  const prices=[row('mobile-mix',1,200000),row('イオシス',1,190000),row('mobile-mix',2,203000)];
  const f=jp.flash(prices,SHOPS_RUNS(1).concat(SHOPS_RUNS(2),SHOPS_RUNS(10)));
  assert.equal(f.latest_at,at(10));assert.equal(f.at,at(10));
  assert.equal(f.count,0);assert.match(jp.renderFlash(f),/這次各店都沒有改價/);
  jp.setLang('ja');assert.match(jp.renderFlash(f),/今回はどの店舗も価格変更なし/);jp.setLang('zh');
  assert.equal(jp.flash(prices,[{shop:'mobile-mix',status:'fetch_error',run_at:at(4)}]),null);
});

test('快報：最新一次沒改價，沿用前一次的漲跌與筆數，中日文標示兩個時間',()=>{
  const previous='2026-10-14T20:08:00+09:00', latest='2026-10-15T01:29:00+09:00';
  const prices=[row('mobile-mix',13,200000),row('イオシス',13,190000),row('アメモバ',13,195000),
    row('mobile-mix',14,203000,{observed_at:previous}),row('イオシス',14,185000,{observed_at:previous}),
    row('アメモバ',14,196000,{observed_at:previous})];
  const runs=[...SHOPS_RUNS(13),...jp.SHOPS.map(shop=>({shop,status:'ok',run_at:previous})),
    ...jp.SHOPS.map(shop=>({shop,status:'ok',run_at:latest})),{shop:'mobile-mix',status:'fetch_error',run_at:at(16)}];
  const f=jp.flash(prices,runs.reverse());
  assert.equal(f.latest_at,latest);assert.equal(f.at,previous);assert.equal(f.count,3);
  assert.equal(f.up.shop,'mobile-mix');assert.equal(f.up.delta,3000);
  assert.equal(f.down.shop,'イオシス');assert.equal(f.down.delta,-5000);
  for (const lang of ['zh','ja']) {
    try {
      jp.setLang(lang);
      const html=jp.renderFlash(f);
      assert.ok(html.includes(jp.dateTime(latest)));assert.ok(html.includes(jp.dateTime(previous)));
      assert.equal((html.match(/（日本時間）/g)||[]).length,2);
      assert.match(html,lang==='zh'?/各店沒有改價。以下是最近一次有改價的抓取：/:/は価格変更なし。直近で価格変更があった取得：/);
      assert.match(html,lang==='zh'?/該次共 3 筆改價/:/その取得での価格変更 3 件/);
      assert.doesNotMatch(html,lang==='zh'?/這次共/:/今回の価格変更/);
    } finally { jp.setLang('zh'); }
  }
});

test('快報回溯：跳過色價、首次觀測、異常價、不成功的批次和非主價',()=>{
  const prices=[row('mobile-mix',7,200000),row('イオシス',7,190000),row('アメモバ',7,195000),
    row('mobile-mix',7,198000,{color:'シルバー'}),row('mobile-mix',7,150000,{condition:'中古上限'}),
    row('mobile-mix',7,180000,{carrier:'docomo'}),row('mobile-mix',8,201000),
    row('イオシス',9,191000), // 沒有成功抓取，不採用
    row('mobile-mix',10,199000,{color:'シルバー'}),
    row('mobile-mix',10,151000,{condition:'中古上限'}),row('mobile-mix',10,181000,{carrier:'docomo'}),
    row('アメモバ',10,160000,{model:'iPhone 17 Pro'}), // 首次觀測
    row('アメモバ',11,500000)]; // 異常價
  const runs=[...SHOPS_RUNS(7),...SHOPS_RUNS(8),{shop:'イオシス',status:'parse_error',run_at:at(9)},
    ...SHOPS_RUNS(10),...SHOPS_RUNS(11),...SHOPS_RUNS(12)];
  const f=jp.flash(prices,runs);
  assert.equal(f.latest_at,at(12));assert.equal(f.at,at(8));assert.equal(f.count,1);
  assert.equal(f.up.delta,1000);assert.equal(f.down,null);
});

test('快報回溯：7 天邊界可採用，超過一毫秒不採用',()=>{
  const prices=[row('mobile-mix',1,200000),row('mobile-mix',8,201000)];
  const included=jp.flash(prices,[...SHOPS_RUNS(8),...SHOPS_RUNS(15)]);
  assert.equal(included.at,at(8));assert.equal(included.count,1);
  const excluded=jp.flash(prices,[...SHOPS_RUNS(8),{shop:'mobile-mix',status:'ok',run_at:'2026-10-15T09:30:00.001+09:00'}]);
  assert.equal(excluded.at,excluded.latest_at);assert.equal(excluded.count,0);
});

test('最近變動：25 筆收合為 10 筆，更多剩 15 筆，展開全部並可收起',()=>{
  const changes=Array.from({length:25},(_,i)=>({...row('mobile-mix',15,201000,{model:'機型 '+i}),old_price:200000,new_price:201000}));
  for (const lang of ['zh','ja']) {
    try {
      jp.setLang(lang);
      const collapsed=jp.renderChanges(changes);
      assert.equal((collapsed.match(/class="jp-change"/g)||[]).length,10);
      assert.match(collapsed,lang==='zh'?/更多（還有 15 筆）/:/さらに表示（残り 15 件）/);
      assert.match(collapsed,/<button type="button"[^>]+aria-expanded="false"[^>]+aria-controls="changes-list"/);
      assert.ok(collapsed.indexOf('機型 0')<collapsed.indexOf('機型 9'));
      assert.doesNotMatch(collapsed,/機型 10/);
      const expanded=jp.renderChanges(changes,true);
      assert.equal((expanded.match(/class="jp-change"/g)||[]).length,25);
      assert.match(expanded,/aria-expanded="true"/);
      assert.match(expanded,lang==='zh'?/>收起<\//:/>閉じる<\//);
      assert.equal(jp.renderChanges(changes,false),collapsed);
      for (const length of [0,1,10]) assert.doesNotMatch(jp.renderChanges(changes.slice(0,length)),/<button/);
      assert.match(jp.renderChanges([]),lang==='zh'?/最近 7 天沒有改價紀錄/:/直近 7 日間の価格変更はありません/);
    } finally { jp.setLang('zh'); }
  }
});
function SHOPS_RUNS(day){return jp.SHOPS.map(shop=>({run_at:at(day),shop,status:'ok',rows:'10',error:''}));}

test('中古切換：比較表、走勢、變動改用中古上限；沒有中古的店標示不收中古',()=>{
  const used=(shop,day,price,extra={})=>row(shop,day,price,{condition:'中古上限',...extra});
  const latest=[row('mobile-mix',1,212000),row('イオシス',1,192000),row('アメモバ',1,200000),
    used('イオシス',1,170000),used('アメモバ',1,175000)];
  const prices=[used('イオシス',1,171000),used('アメモバ',1,175000),used('イオシス',2,170000),row('mobile-mix',2,213000)];
  try {
    assert.equal(jp.setCondition('中古上限'),'中古上限');
    const group=jp.comparison(latest,'iPhone 18 Pro')[0];
    assert.equal(group.highest,175000);assert.equal(group.spread,5000);
    const html=jp.renderComparison({latest,prices:[]},'iPhone 18 Pro');
    assert.match(html,/不收中古/);assert.doesNotMatch(html,/212,000|192,000/);
    const chart=jp.timeline(prices,'iPhone 18 Pro','256GB','all',Date.parse(at(3)));
    assert.deepEqual(chart.series[1],[171000,170000,170000]);assert.ok(chart.series[0].every(v=>v===null));
    assert.match(jp.renderChart(chart,315),/中古・SIMフリー主價走勢/);
    const changes=jp.recentChanges(prices,Date.parse(at(3)));
    assert.equal(changes.length,1);assert.equal(changes[0].new_price,170000);
    jp.setLang('ja');
    assert.match(jp.renderComparison({latest,prices:[]},'iPhone 18 Pro'),/中古買取なし/);
  } finally { jp.setLang('zh'); jp.setCondition('未開封'); }
  assert.equal(jp.setCondition('bogus'),'未開封');
  assert.equal(jp.comparison(latest,'iPhone 18 Pro')[0].highest,212000);
});

test('モバステは比較・中古・履歴・最高価格線に含まれる',()=>{
  for (const condition of ['未開封','中古上限']) {
    jp.setCondition(condition);
    try {
      const prices=[row('イオシス',1,190000,{condition}),row('モバステ',1,200000,{condition}),row('モバステ',2,210000,{condition})];
      const latest=prices.slice(0,1).concat(prices.slice(-1));
      assert.equal(jp.comparison(latest,'iPhone 18 Pro')[0].highest,210000);
      assert.match(jp.renderComparison({latest,prices},'iPhone 18 Pro'),/モバステ/);
      const chart=jp.timeline(prices,'iPhone 18 Pro','256GB','all',Date.parse(at(3)));
      assert.equal(chart.series.length,jp.SHOPS.length+1);
      assert.equal(chart.series[3].at(-1),210000);
      assert.equal(chart.series[jp.SHOPS.length].at(-1),210000);
      const svg=jp.renderChart(chart,800);
      assert.match(svg,/shop-4 jp-high/);assert.doesNotMatch(svg,/shop-3 jp-high/);
      assert.equal(jp.recentChanges(prices,Date.parse(at(3)))[0].shop,'モバステ');
    } finally {jp.setCondition('未開封');}
  }
});
test('48時間を超えた最後の成功を旧データとして両言語で表示する',()=>{
  const runs=[{shop:'モバステ',status:'ok',run_at:at(1)},{shop:'モバステ',status:'fetch_error',run_at:at(3)}];
  assert.equal(jp.shopStatuses(runs,Date.parse(at(3))).at(-1).stale,false);
  assert.equal(jp.shopStatuses(runs,Date.parse(at(3))+1).at(-1).stale,true);
  assert.equal(jp.shopStatuses([],Date.parse(at(3))).at(-1).stale,false);
  try {
    assert.match(jp.renderStatuses(runs,Date.parse(at(4))),/舊資料/);
    jp.setLang('ja');assert.match(jp.renderStatuses(runs,Date.parse(at(4))),/古いデータ/);
  } finally {jp.setLang('zh');}
});

test('無成功紀錄使用中日文 none，不輸出 undefined；日文頁保留正確文字',()=>{
  const fs=require('node:fs');
  const html=fs.readFileSync('site/kaitori/index.html','utf8');
  assert.match(html,/モバステは A〜C ランクの最高買取額です。/);
  assert.doesNotMatch(html,/実際の買取には/);
  for (const [lang,label] of [['zh','尚無紀錄'],['ja','記録なし']]) {
    try {
      jp.setLang(lang);
      const html=jp.renderStatuses([{shop:'モバステ',status:'fetch_error',run_at:at(4)}]);
      assert.ok(html.includes(label));assert.doesNotMatch(html,/undefined/);
    } finally {jp.setLang('zh');}
  }
});
test('快照超過48小時的舊價保留標記但排除最高、價差及最高價線',()=>{
  const runs=[{shop:'モバステ',status:'ok',run_at:at(1)},
    {shop:'イオシス',status:'ok',run_at:at(4)}];
  const end=Date.parse(at(4));
  assert.equal(jp.referenceTime({runs}),end);
  assert.equal(jp.referenceTime({runs,generated_at:at(3)}),Date.parse(at(3)));
  for(const condition of ['未開封','中古上限']) {
    jp.setCondition(condition);
    try {
      const latest=[row('モバステ',1,210000,{condition}),row('イオシス',4,200000,{condition})];
      const data={latest,prices:latest,runs,generated_at:at(4)};
      const group=jp.comparison(latest,'iPhone 18 Pro',jp.staleShops(runs,end))[0];
      assert.equal(group.highest,200000);assert.equal(group.spread,null);
      const chart=jp.timeline(latest,'iPhone 18 Pro','256GB','all',end,runs);
      assert.equal(chart.series[3].at(-1),210000);
      assert.equal(chart.series[jp.SHOPS.length].at(-1),200000);
      for(const [lang,label,ok] of [['zh','舊資料','抓取正常'],['ja','古いデータ','取得正常']]) {
        jp.setLang(lang);
        const html=jp.renderComparison(data,'iPhone 18 Pro');
        const cell=html.match(/<td data-label="モバステ"[^>]*>[\s\S]*?<\/td>/)[0];
        assert.match(cell,/¥210,000/);assert.ok(cell.includes(label));assert.doesNotMatch(cell,/jp-best|jp-badge/);
        const status=jp.renderStatuses(runs,end).split('<article>').at(-1);
        assert.ok(status.includes(label));assert.ok(!status.includes(ok));assert.match(status,/2026-10-01/);
      }
      const stale=jp.staleShops(runs,Date.parse(at(7)));
      assert.equal(jp.comparison(latest,'iPhone 18 Pro',stale)[0].highest,null);
      assert.equal(jp.timeline(latest,'iPhone 18 Pro','256GB','all',Date.parse(at(7)),runs).series[jp.SHOPS.length].at(-1),null);
    } finally {jp.setCondition('未開封');jp.setLang('zh');}
  }
});


test('モバステ來源連結涵蓋比較表與最近變動，拒絕偽裝網域及非 HTTPS',()=>{
  for (const source_url of ['https://pastec.net/iphone/?a=1&b=2','https://pastec.net.evil.test/','http://pastec.net/','javascript:alert(1)']) {
    const prices=[row('モバステ',1,200000,{source_url}),row('モバステ',2,210000,{source_url})];
    const htmls=[jp.renderComparison({latest:prices.slice(-1),prices},'iPhone 18 Pro'),
      jp.renderChanges(jp.recentChanges(prices,Date.parse(at(2))))];
    for (const html of htmls) {
      if (source_url.startsWith('https://pastec.net/')) assert.match(html,/<a href="https:\/\/pastec.net\/iphone\/\?a=1&amp;b=2"/);
      else assert.doesNotMatch(html,/<a href=/);
    }
  }
});

test('歷史最高價只在各店最後成功超過48小時後排除停更店家',()=>{
  const prices=[row('モバステ',1,210000),row('イオシス',1,200000)];
  const runs=[{shop:'モバステ',status:'ok',run_at:at(1)},
    ...[1,2,3,4].map(day=>({shop:'イオシス',status:'ok',run_at:at(day)}))];
  const chart=jp.timeline(prices,'iPhone 18 Pro','256GB','all',Date.parse(at(4)),runs);
  const highestAt=time=>chart.series[jp.SHOPS.length][chart.times.indexOf(time)];
  assert.equal(highestAt(Date.parse(at(1))),210000);
  assert.equal(highestAt(Date.parse(at(3))),210000); // 正好 48 小時仍有效
  assert.equal(highestAt(Date.parse(at(3))+1),200000);
  assert.equal(highestAt(Date.parse(at(4))),200000);
  const restored=jp.timeline(prices,'iPhone 18 Pro','256GB','all',Date.parse(at(5)),[
    ...runs,{shop:'モバステ',status:'fetch_error',run_at:at(4)},
    {shop:'モバステ',status:'ok',run_at:at(5)},
    {shop:'モバステ',status:'ok',run_at:'invalid'}]);
  const best=restored.series[jp.SHOPS.length];
  assert.equal(best[restored.times.indexOf(Date.parse(at(4)))],210000); // 最後成功以前一律有效
  assert.equal(best.at(-1),210000); // 同價成功也恢復
  const observed=jp.timeline([...prices,row('モバステ',4,211000)],'iPhone 18 Pro','256GB','all',Date.parse(at(4)));
  assert.equal(observed.series[jp.SHOPS.length].at(-1),211000); // 無 runs 時以觀測續期
  const expired=jp.timeline(prices,'iPhone 18 Pro','256GB','all',Date.parse(at(4)));
  assert.equal(expired.series[jp.SHOPS.length][0],210000);
  assert.equal(expired.series[jp.SHOPS.length].at(-1),null);
});

test('同價每天成功但公開runs只留最近7天，全部與30天歷史最高價仍全程有效',()=>{
  const prices=[row('モバステ',1,210000)]; // 同價不追加 prices
  const dailyRuns=Array.from({length:20},(_,i)=>({shop:'モバステ',status:'ok',run_at:at(i+1)}));
  const end=Date.parse(at(20));
  const publicRuns=dailyRuns.filter(r=>Date.parse(r.run_at)>=end-7*86400000);
  for (const days of ['all','30']) {
    const chart=jp.timeline(prices,'iPhone 18 Pro','256GB',days,end,publicRuns);
    assert.equal(chart.start,Date.parse(at(1)));
    assert.equal(chart.end,end);
    assert.ok(chart.series[jp.SHOPS.length].every(price=>price===210000));
    assert.deepEqual(chart,jp.timeline(prices,'iPhone 18 Pro','256GB',days,end,[dailyRuns.at(-1),...publicRuns]));
    // 比對完整紀錄，裁切前後每個歷史時點的最高價都相同。
    const full=jp.timeline(prices,'iPhone 18 Pro','256GB',days,end,dailyRuns);
    assert.ok(full.series[jp.SHOPS.length].every(price=>price===210000));
  }
});

test('販賣價依機況與容量取最低，保留等級連結，48小時邊界與白名單網址',()=>{
  jp.setLang('zh');
  const sell=(condition,price,extra={})=>row('イオシス',8,price,{condition,last_checked:'2026-11-08T09:00:00+09:00',source_url:'https://iosys.co.jp/items/123',...extra});
  const data={generated_at:'2026-11-10T09:00:00+09:00',sell:[sell('未使用品',180000),sell('未使用品',175000),sell('中古A',140000),sell('中古B',130000),sell('中古C',120000),sell('中古C',1,{carrier:'docomo'}),sell('中古C',150000,{storage:'512GB'})]};
  jp.setCondition('未開封');
  assert.equal(jp.sellMinima(data.sell,'iPhone 18 Pro')[0].price_jpy,175000);
  assert.doesNotMatch(jp.renderSell(data,'iPhone 18 Pro'),/舊資料|jp-outdated/);
  jp.setCondition('中古上限');
  assert.deepEqual(jp.sellMinima(data.sell,'iPhone 18 Pro').map(r=>r.price_jpy),[120000,150000]);
  let html=jp.renderSell({...data,generated_at:'2026-11-10T09:00:01+09:00'},'iPhone 18 Pro');
  assert.match(html,/舊資料/);assert.match(html,/jp-outdated/);assert.match(html,/中古C/);assert.match(html,/href="https:\/\/iosys.co.jp\/items\/123"/);
  assert.equal(jp.renderSell({},'iPhone 18 Pro'),'');
  assert.equal(jp.renderSell({sell:[]},'iPhone 18 Pro'),'');
  html=jp.renderSell({sell:[sell('中古B',1,{source_url:'https://iosys.co.jp.evil.test/'})]},'iPhone 18 Pro');
  assert.doesNotMatch(html,/<a /);
  jp.setLang('ja');assert.match(jp.renderSell(data,'iPhone 18 Pro'),/販売価格/);
  jp.setLang('zh');jp.setCondition('未開封');
});


test('販賣價同價優先等級再依網址排序',()=>{
  jp.setCondition('中古上限');
  const rows=[['中古C','0'],['中古B','1'],['中古A','z'],['中古A','a']].map(([condition,suffix])=>
    row('イオシス',8,120000,{condition,source_url:'https://iosys.co.jp/items/'+suffix}));
  const best=jp.sellMinima(rows,'iPhone 18 Pro')[0];
  assert.equal(best.condition,'中古A');
  assert.equal(best.source_url,'https://iosys.co.jp/items/a');
  jp.setCondition('未開封');
});

test('販賣價確認文字與無效時間，缺產生時間用最新成功抓取',()=>{
  jp.setCondition('中古上限');
  const sell=row('イオシス',8,120000,{condition:'中古B',last_checked:'2026-11-08T09:00:00+09:00'});
  const runs=[{shop:'イオシス',status:'ok',run_at:'2026-11-10T09:00:01+09:00'},
    {shop:'イオシス',status:'fetch_error',run_at:'2026-11-20T09:00:00+09:00'}];
  for (const lang of ['zh','ja']) {
    jp.setLang(lang);
    let html=jp.renderSell({sell:[sell],runs},'iPhone 18 Pro');
    assert.match(html,/jp-outdated/);
    assert.ok(html.includes('<small>確認：2026-11-08 09:00（日本時間）</small>'));
    assert.doesNotMatch(jp.renderSell({sell:[sell],runs:[{...runs[0],run_at:'2026-11-10T09:00:00+09:00'},runs[1]]},'iPhone 18 Pro'),/jp-outdated/);
    for (const last_checked of ['', 'invalid', null, '2026-11-08T09:00:00']) {
      html=jp.renderSell({sell:[{...sell,last_checked}],runs,generated_at:'2026-11-20T09:00:00+09:00'},'iPhone 18 Pro');
      assert.ok(html.includes('<small>確認：—（日本時間）</small>'));
      assert.doesNotMatch(html,/jp-outdated|舊資料|古いデータ/);
    }
  }
  jp.setLang('zh');jp.setCondition('未開封');
});
