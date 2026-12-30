# 光明與黑暗III（Shining Force III）繁體中文化補丁

SEGA Saturn《Shining Force III》的玩家自製繁體中文化補丁。涵蓋第一部、第二部、第三部與特典光碟（Premium Disc），可以單獨或一起套用。

- 可直接套用在**日文原版**光碟映像，也可以套用在**有愛漢化（陳志東）簡體中文版**上；兩種來源套用後結果相同。
- 原始映像不會被修改，程式會另外輸出新的 BIN/CUE。
- 本儲存庫與補丁都**不含遊戲本體**，請使用您自己擁有的光碟所製作的映像檔。

## 下載與使用

請到 [Releases](../../releases) 下載最新版的壓縮檔，解壓後執行 `SF3_TC_Patcher.exe`：

1. `SF3_TC_Patcher.exe` 與 `patchdata.zip` 放在同一個資料夾（`patchdata.zip` 不要解壓縮）。
2. 選擇或拖入各光碟的 `.cue`（或 `.iso`），程式會自動辨識是哪一片。
3. 按「開始套用」，完成後輸出 `SF3_Scenario1_TC.cue` 等檔案。

需求：Windows 10／11（使用系統內建的 .NET Framework，不需另外安裝）。詳細說明、支援的光碟版本與映像格式請見壓縮檔內的《使用說明.txt》（與本儲存庫的 [`release/使用說明.txt`](release/使用說明.txt) 相同）。

### 支援的光碟

| 光碟 | 日文原版 | 有愛漢化簡中版 |
|---|---|---|
| 第一部 王都的巨神 | GS-9175 V1.006、V2.005¹ | 完美漢化 1.1 |
| 第二部 被狙擊的神子 | GS-9188 V1.003、V2.000 | 完美漢化 1.02 |
| 第三部 冰壁的邪神宮 | GS-9203 V1.001 | 完美漢化 1.0 |
| 特典光碟 | 610-6979 V1.000 | （無） |

¹ 玩家測試回報（[#9](https://github.com/Chienlin1014/ShiningForce3-TC-Patch/issues/9)）：套用過程正常、沒有錯誤訊息，進入遊戲對話後可以自由行走。
已知限制（[#10](https://github.com/Chienlin1014/ShiningForce3-TC-Patch/issues/10)）：V2.005 的程式和 V1.006 不同，實驗性功能「同伴好感度加點 2 倍」只有接力攻擊的部分有效，回復／輔助同伴的加倍無法套用（套用時會顯示「略過「好感度加點 2 倍（輔助）」」）；其餘內容與選項正常。目前沒有 V2.005 映像可以分析，暫時無法修正。

映像格式：BIN/CUE（單一 BIN 或每軌一個 BIN）、ISO/CUE、單獨的 `.iso`。

## 補丁內容

- 全劇情、選單、道具、魔法、特技、職業、人物介紹繁體中文化。
- 譯名改為台灣玩家較熟悉的版本，三部之間統一（例如：梅迪恩、辛比歐斯、丹達烈、普魯桑、血雨部隊）。
- 道具、武器、魔法、職業、必殺技、敵人名稱對照日文原意重新校訂。
- 全部譯文與電腦原生版 [SF3-PC-Origin](https://github.com/Chienlin1014/SF3-PC-Origin) 統一，以重新潤飾過的電腦版譯文為準。
- 對照日文原文修正數十處誤譯與錯字，並逐字檢查字型，修正畫錯的字形。
- 中文字型統一改用開源點陣字型 Fusion Pixel 12px（繁體版），所有漢字大小、風格一致。
- 章節標題卡、特典光碟的模式選單與影片選擇畫面改為繁體中文。
- 標題畫面與「Now Loading」讀取畫面保留日文原版。
- 遊戲內取名畫面的字表為中文；四片光碟共用同一套字表，存檔可跨部繼承。
- 修正原版加洛修（Garosh）第三次轉職後 20～29 級升級反而扣 HP 的錯誤。
- 修正原版第一部鋼（Hagane）20～29 級升級時 MP 幾乎不成長的錯誤。
- 修正原版巴納德（Bernard）轉職後速度起始值多 1 的錯誤（#3）。
- 可選用「角色成長最大化（不用凹點）」：套用時勾選，升級時各項能力的隨機加成一律取最高值（指令列加 `--max-growth`）。
- 可選用「第三部改用特典光碟重畫的光轉頭像」：辛比歐斯、丹達烈、愛鈴、朱里安、梅迪恩、坎貝爾、艾科爾 7 人的光轉頭像改用特典光碟的版本。頭像在套用時從玩家自己的特典光碟映像讀取，補丁不附帶任何圖檔（指令列加 `--pd-portraits`）。
- 實驗性功能（套用時勾選，預設不開；尚未經過完整實機測試，**使用前請先備份存檔**）：
  - 打怪經驗值 2 倍（`--exp-x2`）
  - 打怪金錢 2 倍（`--gold-x2`）
  - 同伴好感度加點 2 倍（`--friend-x2`）
  - 摯友判定失敗時不扣好感度（`--friend-nodrop`，原版失敗扣 10 點）

## 從原始碼建置

建置需要您自己的光碟映像：日文原版四片與有愛漢化簡中版三片。遊戲的原始檔案（文字、圖片）都由腳本從映像中擷取，不收錄在本儲存庫。

環境：Python 3.12 以上，以及

```
pip install opencc numpy pillow scipy
```

遊戲文字的漢字使用 Fusion Pixel 12px 繁體版（`fonts/fusion-pixel/`，SIL Open Font License 1.1）；章節標題卡與特典選單使用 Windows 內建的微軟正黑體，標點等符號缺字時以細明體補。

```
cd tools
# 1. 從光碟擷取素材，並繪製繁中章節標題卡與特典選單
python -X utf8 prepare_assets.py --jp 第一部.cue 第二部.cue 第三部.cue 特典.cue --cn 簡中第一部.cue 簡中第二部.cue 簡中第三部.cue
# 2. 簡體 → 台灣繁體，套用譯名表、修正與電腦原生版的譯文（產生 data/text_<disc>_zht.json）
python -X utf8 convert.py
# 3. 產生繁中文字檔 X5*.BIN（含字型）
python -X utf8 build_x5.py ../work/scratch ../work/x5 sc1 sc2 sc3 pd
# 4. 產生 patchdata.zip
python -X utf8 make_patch.py ../work/scratch ../work/x5 ../release/SF3_TC_Patch 1.5.3   # 最後是版本號，會顯示在補丁程式的標題列
```

第一部標點與符號的字形來源之一是 Meng昕 的第一部繁中字型補丁（`patch.csv`，不收錄於本儲存庫），請以環境變數 `SF3_MENG_PATCH_CSV` 指定其路徑。

Windows 套用程式為單一 C# 檔，使用 .NET Framework 4 內建的編譯器即可建置，不需安裝 Visual Studio：

```
C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /target:winexe /codepage:65001 /optimize ^
  /r:System.IO.Compression.dll /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll ^
  /out:SF3_TC_Patcher.exe tools\winpatcher\SF3TCPatcher.cs
```

也可以直接用 Python 版套用：`python tools/patcher.py --out 輸出資料夾 A.cue B.cue …`（需與 `patchdata.zip`、`disc.py`、`x5.py` 放在同一資料夾）。

## 目錄結構

| 路徑 | 內容 |
|---|---|
| `tools/disc.py` | Saturn BIN/CUE 讀寫：讀取 ISO9660 檔案、替換檔案後重新輸出映像（含 EDC/ECC） |
| `tools/x5.py` | 遊戲文字容器 `X5*.BIN` 的解析與重建 |
| `tools/textdb.py` | 解碼簡中版文字 |
| `tools/convert.py` | 簡轉繁、套用譯名表、位置性修正 |
| `tools/native_text.py` | 比對電腦原生版 SF3-PC-Origin 的譯文並帶入本補丁（`python native_text.py SF3-PC-Origin資料夾`） |
| `tools/tcfont.py` | 繁中字形來源（12／13 列點陣字；漢字取自 Fusion Pixel，缺字以其部件拼字） |
| `tools/build_x5.py` | 產生繁中 `X5*.BIN` |
| `tools/cards.py`、`tools/pdmenu.py` | 繪製繁中章節標題卡與特典選單 |
| `tools/prepare_assets.py` | 從光碟擷取建置所需素材 |
| `tools/make_patch.py` | 打包 `patchdata.zip`（manifest＋替換檔案） |
| `tools/patcher.py`、`tools/winpatcher/` | 套用程式（Python 版／Windows C# 版） |
| `data/text_*_zhs.json` | 有愛漢化簡中原文（解碼後） |
| `data/text_*_zht.json` | 繁中成品文字 |
| `data/native_wording.json`、`data/native_fill.json` | 電腦原生版的譯文（舊句 → 新句）與補上的空白文字，由 `convert.py` 最後套用 |
| `data/names/` | 人名、地名、道具、魔法、敵人等日中譯名對照表 |
| `fonts/fusion-pixel/` | Fusion Pixel 12px 繁體版點陣字型（BDF）與其授權檔 |
| `release/使用說明.txt` | 發布用的使用說明 |

## 製作與感謝

- 原簡體中文翻譯：有愛漢化（陳志東）
- 第一、二部繁體中文字型補丁：Meng昕
- 中文點陣字型：[Fusion Pixel Font](https://github.com/TakWolf/fusion-pixel-font)（TakWolf；收錄 Ark Pixel、Cubic 11、Galmuri 等開源字體）
- 本繁體中文修訂版：在以上作品的基礎上重新整理文字、修訂譯名、對照日文校正，並改為直接套用到日文原版光碟。

感謝所有前輩漢化者的付出。

## 授權

本專案的程式碼與資料（`tools/`、`data/`，含 Windows 版套用程式原始碼與字型資料）以 [MIT 授權](LICENSE) 開源。

MIT 授權**不包含**下列內容，它們的權利屬於各自的權利人，請勿用於商業用途：

- 遊戲本身的文字、圖像、字型等內容（© SEGA）。
- 源自有愛漢化（陳志東）簡體中文翻譯的翻譯文字與譯名，權利歸原譯者。
- `fonts/fusion-pixel/` 的 Fusion Pixel 字型：以 SIL Open Font License 1.1 授權，見該資料夾的 `OFL.txt` 與 `LICENSES/`。

## 聲明

Shining Force III © SEGA。本專案為玩家自製的非官方作品，與 SEGA 無關。本儲存庫不提供、也不協助取得遊戲映像。
