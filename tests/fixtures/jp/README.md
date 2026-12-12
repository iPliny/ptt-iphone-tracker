# 日本買取頁 HTML fixture

2026-10-07 23:17–23:20 日本時間，以 curl_cffi `impersonate="chrome"`、`Accept-Language: ja-JP,ja;q=0.9` 在 GitHub Actions 依序擷取。イオシス相鄰請求間隔至少 60 秒。原始擷取驗收：https://github.com/iPliny/ptt-iphone-tracker/actions/runs/37635385400

- `mobilemix.html`：https://mobile-mix.jp/?category=7 。保留 18 Pro／Pro Max 六個容量列、緊接的狀態與顏色表單，以及一個非 18 Pro 商品。去除 CSRF、非顏色 input、按鈕、樣式與事件處理器，保留實際商品／價格／色名／減價／不收條件。
- `iosys-pro.html`、`iosys-max.html`：分別擷取 `https://k-tai-iosys.com/pricelist/smartphone/iphone/iphone18-pro/`、`https://k-tai-iosys.com/pricelist/smartphone/iphone/iphone18-pro-max/`；各保留 docomo 與国内版 SIMフリー兩組、四個容量。保留 `.carrer`（原站拼法）、`.name`、`.s-price`、`.a-price`、`.c-price`。
- `amemoba-pro.html`、`amemoba-max.html`：分別擷取 `https://amemoba.com/smartphone/iphone/iphone-18-pro/`、`https://amemoba.com/smartphone/iphone/iphone-18pro-max/`；各保留国内版 SIMフリー與 au 兩組、四個容量，以及原頁 `#h1_date time`。

所有 fixture 的商品與金額皆保留原值；測試的格式變體在測試函式內另行建構。`tests/jp_preview.py` 以這些 fixture 產生**示意歷史**，不代表真實歷史行情，且拒絕寫入專案的 `data/`。

## 2026-10-24 Duo 真實頁面

由本機既有 `jp.buyback.fetch` 依序取得（遵守節流），未遇封鎖，未使用代理。

- mobile-mix：https://mobile-mix.jp/?category=7
- イオシス：https://k-tai-iosys.com/pricelist/smartphone/iphone/iphone-duo/
- アメモバ：https://amemoba.com/smartphone/iphone/iphone-duo/ （從 iPhone 列表確認入口）

- `mobilemix-duo.html`：原始 HTML SHA-256 `b4b7aa91d84159c78c898953b2caa2ed61d76f1a159154714c0f9d24860aadb9`；保留全部 Duo 商品列、價格與 mobile-mix 色價控制項，移除連結與非解析欄位。
- `iosys-duo.html`：原始 HTML SHA-256 `88ff5a847539bfe9f4e61780123718ee9640ff5ea6609a0a0facc5ba54755820`；保留全部 Duo 商品列、價格與 mobile-mix 色價控制項，移除連結與非解析欄位。
- `amemoba-duo.html`：原始 HTML SHA-256 `1e5b07292481dbb829980f630764a565a8e04b4600ec1c8592d5f349e8979f0d`；保留全部 Duo 商品列、價格與 mobile-mix 色價控制項，移除連結與非解析欄位。

海外版排除／混入別機型的測試變體由上述片段明確替換產生，不當作真實店家報價。

## 2026-10-30 本機家用 IP 範例

POYU 於 **2026-10-30 家用 IP** 實抓並提供原始 HTML；本次只讀取 probe 檔案，未重新連線。下列 SHA-256 均針對完整原始檔，不是裁切後 fixture；沒有另行推定擷取時分。

| 裁切 fixture | 來源網址 | 原始 HTML SHA-256 |
|---|---|---|
| `local-pastec-index.html` | https://pastec.net/iphone | `e57a2b035e80205970a7cfd15bbbed6510e706abddb8812f89d24328477ae45c` |
| `local-pastec-17pro256.html` | https://pastec.net/iphone/iphone17pro256gb?purchase_type=net | `208b05c3eb72b8efba0dc96882ae82539019f65f7ccc14efe544c907d211aa1d` |
| `local-iosys-index.html` | https://iosys.co.jp/items/smartphone/iphone | `bbaa9da45d9b32cc7163a493b52f422f0eff1badf3de4f476b05ede5bff9f01f` |
| `local-iosys-17pro.html` | https://iosys.co.jp/items/smartphone/iphone/iphone17_pro | `465116eed1e7463e62e69f9c9cda68dd7ea337e5693991d7d5498697e406c98f` |

- pastec 目錄只留 17 Pro 256GB 與用來驗證排除的 17e 256GB 名稱、郵送／店頭連結；規格頁只留機型、容量、SIMフリー標記與機況價格表。未開封／中古上限共 2 筆，開封新品及ジャンク不納入。
- イオシス目錄只留四個已確認機型入口。商品頁只留 7 件商品的名稱、等級、價格、商品連結與原始分頁，含重複規格、Pro Max、電信版及利用限制▲；聚合後 6 筆。測試中的改價、缺欄及後頁為明示合成變體，不是真實店家後續報價。
- 全部裁切檔移除 script、追蹤碼、圖片、form/input、session／個人化內容與事件屬性；商品價格與名稱保留原值。
- `suruga.html` 僅用於判讀，沒有複製到公開 repo：來源 https://www.suruga-ya.jp/kaitori/search_buy?search_word=iPhone ，原始 SHA-256 `597239ea8696f8a3c33137f476353091a245dc9b98e0de6b3d895dbef46c50c3`。沒有目標手機價格，故不建立 parser／fixture，細節見 `docs/local-crawler.md`。

### 2026-11-03 停更查核

`iosys-live-20261103.html`：本機以既有 `jp.buyback.fetch` 擷取 https://k-tai-iosys.com/pricelist/smartphone/iphone/iphone18-pro/ ，HTTP 200，既有 parser 解析 40 筆。原 HTML SHA-256 `a3947a5e4c24a7f6d6f585dc038da2bea6b549b5f47b8a2e044de3ea385f6a51`。fixture 只保留商品列的 name、carrer、s-price、a-price，data-group-id 改為 fixture；沒有改價格或名稱。此證據僅代表本機可讀，不能證明 Actions 的失敗是 403。

### 2026-11-04 モバステ頁面版型

`local-pastec-17pro256-20261104.html`：以既有 `jp.local.fetch` 擷取 https://pastec.net/iphone/iphone17pro256gb?purchase_type=net ，原始 HTML SHA-256 `6b289b9b4f13e2794064e318622411367c0538b0f8f0129713bca177864a5660`。只保留機型、SIMフリー 標記與各等級價格表，移除圖片、宣傳橫幅和表單；機型、等級與價格維持原值。

同日另擷取 18 Pro Max 與 Duo 的 256GB 規格頁；實際回傳舊版版型，非新版。fixture 只保留機型卡與價格表，內容未改：
- `local-pastec-iphone18promax256gb-20261104.html`：https://pastec.net/iphone/iphone18promax256gb?purchase_type=net ，原始 SHA-256 `3308700397f586c0dc14a77181c115de39c94aff80f341922d233605c985568c`。
- `local-pastec-iphoneduo256gb-20261104.html`：https://pastec.net/iphone/iphoneduo256gb?purchase_type=net ，原始 SHA-256 `a2c62382092afd8b9b2b5eafbdb6ec366e92c2a3e007737cf8a76cff47f1bab8`。

### 2026-11-07 停更告警

`local-runs-watch.csv` 為合成資料，沿用實際 `jp/local/runs.csv` 的 `run_at,shop,status,rows,error` 欄位與已確認店名「モバステ」「イオシス」；時間、筆數、失敗內容供離線測試使用，沒有複製私人紀錄。

### 2026-12-13 モバステ機型卡改版

`local-pastec-iphone18pro256gb-20261213.html`：以既有 `jp.local.fetch` 擷取 https://pastec.net/iphone/iphone18pro256gb?purchase_type=net ，原始 HTML SHA-256 `f7599ba5c2e7590de0fdd0481881995bcb0e5ef71c6ee7dbd039e851bfc33b82`。機型卡外層由 `.assess__model-card-content` 改為 `.assess__model-card`。只保留機型、SIMフリー 標記與價格表，移除圖片與色別減價備註；機型、等級與價格維持原值。
