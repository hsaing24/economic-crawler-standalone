# 新北市經發局網站爬蟲

可獨立執行的經發局公開網站爬蟲，將網頁保存為 Markdown，保留標題、表格、附件名稱及完整連結。這份專案包含已完成的 **928 份 Markdown 文件**，以及來源網頁、來源網址與核對紀錄。

不需要原本的 QAbot 主專案、後端 API、Ollama、LightRAG 或 Neo4j。網站網址中的 `/Api/` 是經發局網站的路徑。

## 先看已爬完的資料

閱讀現成資料不需要安裝 Python：

- [全部 928 份文件清單](crawl_runs/fresh_table_20261126_175755/README.md)
- [工廠登記：表格與下載連結範例](crawl_runs/fresh_table_20261126_175755/pages/工廠登記_0ae520a895c6.md)
- [本輪爬取與格式說明](crawl_runs/fresh_table_20261126_175755/本輪重爬說明.md)
- [網站導覽及問題報告](crawl_runs/fresh_table_20261126_175755/REPORT.md)
- [新聞、公告分頁核對](crawl_runs/fresh_table_20261126_175755/coverage_indexes.md)

這 928 份包含列表、申辦說明、新聞、問答等頁面，不代表 928 篇申辦正文。資料為 2026-11-26 的爬取批次；內容可能有期限，使用前請核對原網址。附件及圖片連結已保留，沒有讀取附件內文或執行 OCR。

## 在朋友的電腦執行（Windows）

1. 安裝 **Python 3.12**，安裝時勾選 **Add Python to PATH**。
2. 從 GitHub 的 **Code → Download ZIP** 下載，或使用 Git 複製儲存庫。
3. **完整解壓縮整份專案**，進入含 `run.py`、`app/`、`requirements.txt` 的資料夾。
4. 雙擊 **Start_Crawler.bat**。第一次會自動建立專用 `.venv` 並安裝套件，需要網路。
5. 新結果會寫入 `crawl_runs/fresh_table_執行時間/`，不覆蓋附帶的完成批次。

只要檢查環境而不啟動爬蟲，先執行 **Setup.bat**，再執行 **Check_Package.bat**。

這是 Python 專案，不是免安裝的單一 exe。不要把別台電腦的 `.venv` 搬過來；請在自己的電腦建立環境。

## 用終端機執行

在專案根目錄開啟 PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 run.py --check
.\.venv\Scripts\python.exe -X utf8 run.py
```

短程試跑（只處理 3 個網址）：

```powershell
.\.venv\Scripts\python.exe -X utf8 app\crawler.py --max-pages 3 --problem-limit 0
```

`--max-pages` 限制處理的網址數，包含轉址與略過，不代表一定產出相同數量的 Markdown。

手動續跑（把路徑換成自己的輸出資料夾）：

```powershell
.\.venv\Scripts\python.exe -X utf8 app\crawler.py --resume --problem-limit 0 --output "crawl_runs\fresh_table_你的執行時間"
.\.venv\Scripts\python.exe -X utf8 app\audit.py "crawl_runs\fresh_table_你的執行時間"
.\.venv\Scripts\python.exe -X utf8 app\coverage_indexes.py "crawl_runs\fresh_table_你的執行時間"
```

## 爬取規則

- 以經發局首頁與網站導覽為入口，從網頁連結逐層探索，不限制深度。
- 只抓 `www.economic.ntpc.gov.tw` 的同站頁面；同站轉址繼續，站外轉址只記錄。
- 收集一般連結與圖片地圖 `<area>` 連結。
- HTTP 連線失敗時嘗試同網址 HTTPS，維持憑證驗證。
- 正文優先選擇 `#main`，無可用內容才依序嘗試 `.case-detail-box`、`main`、`article`。
- 移除導覽、側欄等重複區塊；保留標題層級、原表格及原文連結。
- 合併儲存格會展開以保留欄位對應；巢狀表格保留 HTML，避免丟掉內容。
- 修復不完整的圖片標籤，避免吞掉後方文字或下載連結；連結提示換行不會破壞表格。
- 對完全相同的擷取內容去重，每頁保存成果與進度。
- 完整啟動模式遇到問題只記錄、不因累積三個問題停止。
- 不下載附件做內容解析，不執行任意 JavaScript，不讀取圖片或影片內容。

完成只代表已探索完目前找到的公開連結；網站導覽不列出所有新聞或未連結頁，不能據此保證整個網站每一頁都已收齊。

## 檔案位置

```text
Start_Crawler.bat       完整爬取入口
Setup.bat               建立本機套件環境
Check_Package.bat       檢查環境及附帶文件
run.py                  獨立入口
requirements.txt        已測試的套件版本
app/
  full_run.py           完整爬取及核對流程
  crawler.py            網頁抓取、轉址及進度
  table_markdown.py     保留表格與連結的轉換
  audit.py              網站導覽核對
  coverage_indexes.py   新聞公告分頁核對
  validate_table_export.py  正文與格式比對
  leak_audit.py          額外漏頁檢查
  test_crawler.py       回歸測試
crawl_runs/
  fresh_table_20261126_175755/
    pages/              928 份 Markdown
    raw_html/           此批原始網頁
    manifest.json       文件與原網址對應
    attachment_index.json  附件連結
    progress.json       進度
    REPORT.md           核對與問題報告
```

## 常見問題

**`ModuleNotFoundError: No module named 'full_run'`**

`full_run` 就是專案裡的 `app/full_run.py`，不是要另外 `pip install` 的套件。請下載整個專案，保留資料夾結構，從根目錄執行 `run.py` 或 `Start_Crawler.bat`，不要只傳一個 `run.py`。

**看到 `[文章](pages/檔名.md)` 是不是沒有內容？**

那是 README 的文件索引，點進去的 `.md` 才是內容。請使用 GitHub 預覽或支援 Markdown 的閱讀器。

**要把資料匯入向量資料庫或知識圖譜嗎？**

目前只有爬取與輸出，不會自動匯入任何資料庫。使用前應區分列表、新聞與申辦正文，保留來源與日期，並另外評估附件和圖片內容是否需要補抓。

## 驗證

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s app -p test_crawler.py
.\.venv\Scripts\python.exe -X utf8 app\validate_table_export.py crawl_runs\fresh_table_20261126_175755
```

回歸測試涵蓋表格及連結、合併儲存格、空白下載按鈕、圖片地圖、畸形圖片標籤、同站轉址、循環轉址、站外排除與續跑。附帶批次 928 份的來源連結、文字片段與表格欄數比對已完成，結果見 `format_validation.json`。
