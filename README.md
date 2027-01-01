# PTCG 牌組機率研究室

PTCG Strategy Assistant 是給寶可夢集換式卡牌遊戲（PTCG）玩家使用的 Windows 桌面工具。它能把牌組與目前場面轉成可分析的牌局，計算取得或使用關鍵牌的機率，並比較不同卡牌操作順序，協助賽前練習與賽後復盤。

## 可以用來做什麼

- **匯入牌組與牌局**：支援台灣官方訓練家網站的牌組代碼，以及 JSON／CSV／文字資料；可保存並還原自己的練習牌局。
- **練習起手與對戰操作**：隨機抽七張、有需要時重抽，再設六張獎賞；管理手牌、牌庫、棄牌區、戰鬥場與備戰席，使用拖曳操作及已支援的卡牌效果／特性。
- **分析關鍵牌機率**：設定卡名、張數、取得／可使用／已使用等目標與截止時點，將已支援的抽牌、檢索、回收、特性及使用限制納入分析。
- **比較策略與資源消耗**：分別搜尋不限喵喵 ex 指定效果，以及禁止該效果的策略，顯示成功率、具體步驟、條件式行動與資源消耗。有限搜尋會標示為目前找到的最佳策略。
- **探索互動式路徑**：依實際抽牌或選牌結果繼續操作、分岔、比較與存讀路徑，查看目前條件下的機率。

卡牌收錄以 H／I／J 標記為主。已綁定的共用效果會納入原機率分析；獨立雙方對戰視窗仍在測試，**所有 H／I／J 卡牌效果及完整雙方勝率分析尚未完成**。功能細節見 [支援卡牌](SUPPORTED-CARDS.md)、[參數化模板](SHARED-EFFECTS.md)及 [雙方對戰進度](HIJ-PREVIEW.md)。

## 下載與啟動

**一般使用者請下載 [最新版 Windows 程式包](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v3.7/PTCG-Windows-3.7.zip)。**

1. 在相容的 Windows 電腦上完整解壓縮 ZIP，保留資料夾內所有檔案。
2. 開啟 `PTCG-Assistant` 資料夾，執行 `PTCG-Assistant.exe`；不要只把 EXE 單獨移出來。
3. 從「檔案 → 匯入」載入牌組／牌局，設定手牌、場面及關鍵牌條件，再開始分析。

Windows 程式包已附 Python、Qt 及所需套件；3.7 也附有雙方對戰所需的離線 Node.js 執行元件，**不用另外安裝 Python、Node.js 或開發套件**。網站匯入需要網路；已有本機牌組／牌局時可使用離線功能。此 Windows 程式包不適用於 macOS 或 Linux。

GitHub 的 `Source code` 與 `PTCG-Source-*.zip` 是原始碼，不是可直接執行的 Windows 程式。開發者啟動方式放在本文最後。

個人牌局與資料庫不包含在下載檔中。更新前請保留自己的 `data` 資料夾與牌局匯出檔；歷史版本的支援範圍、檔案格式與最新版可能不同。各版附件的 `SHA256SUMS.txt` 可用來核對下載檔。

## 版本更迭（由舊到新）

目前版本為 **3.7**，規則修訂為 `3.7-parameterized-effects-2`。同版本內的修正不另改版號；詳細更新內容依日期列於 [完整版本更迭](docs/VERSION-HISTORY.md)。

下表依版本順序列出功能演進。已留存的版本提供 Windows 程式下載；未留存的版本只有更新紀錄，不重建缺失的安裝包。

| 版本 | 主要變更 | 已留存程式包 |
|---|---|---|
| 0.1 | 建立牌組／牌局管理、H／I／J 範圍檢查與精確抽牌機率。 | 未留存 |
| 0.2 | 加入台灣官方牌組代碼匯入，修正封裝後的網路匯入。 | 未留存 |
| 0.3 | 新增對戰桌面、戰鬥場／備戰席及手牌管理。 | 未留存 |
| 0.4 | 新增測起手、重抽紀錄、六張獎賞及首批互動卡牌效果。 | 未留存 |
| 0.5 | 加入拖曳使用、場面調整、檢索與寶可夢特性。 | [下載 Windows](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v0.5/PTCG-Windows-0.5.zip) |
| 0.6 | 分開牌組與桌面頁面，修正條件刪除及特性操作。 | 未留存 |
| 0.7 | 每席限一隻寶可夢，將已支援效果納入策略試算。 | 未留存 |
| 0.8 | 顯示取得關鍵牌的達成方式與操作紀錄。 | 未留存 |
| 0.9 | 簡化機率摘要與達成方式，移除額外抽牌欄位。 | 未留存 |
| 1.0（原 0.10） | 修正下回合開始的計算時點與留手機率；原版本為 0.10。 | [下載 Windows](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v1.0/PTCG-Windows-1.0.zip) |
| 1.1 | 依卡牌種類拆分抽牌／檢索，區分支援者使用權。 | 未留存 |
| 1.2 | 加入高級球→喵喵與戰鬥鑼→月石的精確路線分析。 | 未留存 |
| 1.3 | 操作路線依當下公開牌況調整，顯示條件式後續。 | 未留存 |
| 1.4 | 合併連貫步驟，將規則說明獨立呈現。 | 未留存 |
| 1.5 | 成功事件納入本回合合法使用，並比較操作順序。 | [下載 Windows](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v1.5/PTCG-Windows-1.5.zip) |
| 1.6 | 比較莉莉艾／月光循環先後順序，加入牌庫／卡獎張數。 | 未留存 |
| 1.7 | 合法查看牌庫後保留已知張數，繼續條件化分析。 | 未留存 |
| 1.8 | 整理零機率結果與順序比較，集中規則說明。 | 未留存 |
| 1.9 | 重新編排可見分支編號，增加路線間距。 | 未留存 |
| 2.0 | 分開最後持有／本回合已使用，簡化月光循環準備敘述。 | [下載 Windows](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v2.0/PTCG-Windows-2.0.zip) |
| 2.1 | 補上先抽牌／回收後取得喵喵的整回合策略。 | 未留存 |
| 2.2 | 合併實際操作相同的策略與檢索分支。 | 未留存 |
| 2.3 | 簡化高級球代價敘述並保護關鍵牌。 | 未留存 |
| 2.4 | 匯入時以完整卡文模板辨識已支援效果。 | 未留存 |
| 2.5 | 修正基本能量名稱與種類辨識。 | [下載 Windows](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v2.5/PTCG-Windows-2.5.zip) |
| 2.6 | 加入上回合昏厥條件及更多草系牌組效果。 | 未留存 |
| 2.7 | 調整必要檢索來源及多目標資源優先順序。 | 未留存 |
| 2.8 | 比較先取得喵喵／先建立抽牌來源及特性／支援者順序。 | 未留存 |
| 2.9 | 新增依卡種、取得／使用事件與分析期限的機率分析。 | 未留存 |
| 3.0 | 重構四頁工作流程、選單、收合資訊與機率呈現。 | [下載 Windows](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v3.0/PTCG-Windows-3.0.zip) |
| 3.1 | 新增分析進度及可分岔、存讀與比較的互動式路徑。 | 未留存 |
| 3.2 | 移除重複快捷列並修復回合／抽牌選單。 | 未留存 |
| 3.3 | 統計與互動路徑共用同次分析，簡化可能牌況與選牌。 | 未留存 |
| 3.4 | 分階段支付代價／選牌，統一節點卡況上限及回合截止。 | 未留存 |
| 3.5 | 合併等價卡況、固定分析條件快照並整理四頁介面。 | [下載 Windows](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v3.5/PTCG-Windows-3.5.zip) |
| 3.6 | 分別搜尋不限喵喵／禁止喵喵的最佳候選，加入資源消耗比較。 | 未留存 |
| 3.7（最新版） | 補齊已支援回收與草系效果、牌局匯入及所選卡抽牌機率；新增雙方對戰測試與八類參數化模板。 | [下載 Windows](https://github.com/8888good/ptcg-possibility-calculator/releases/download/v3.7/PTCG-Windows-3.7.zip) |

完整的 [版本下載表](MILESTONES.md)另外列出原始碼、校驗檔與各版 Release。0.5、1.0 僅留存 Windows 程式包，沒有完整原始碼；1.5 起的保留版本另有原始碼附件與 Git 標籤。歷史里程碑及既有下載保持不變。

## 從原始碼執行

需要 Python 3.12 以上及相依套件。在專案根目錄執行：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

雙方對戰視窗需要另建離線 Node.js 工作程序，步驟見 [HIJ-PREVIEW.md](HIJ-PREVIEW.md)。程式使用標準庫 SQLite 保存本機資料；`outputs/hij-community-*.json` 是公開卡牌快照，不是使用者資料庫。

測試與目前限制見 [TEST-RESULTS.txt](TEST-RESULTS.txt)及 [TODO.md](TODO.md)。發行保留規則見 [RELEASE-MAINTENANCE.md](RELEASE-MAINTENANCE.md)，第三方來源與授權見 [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)及 [原生引擎聲明](full_engine/THIRD_PARTY_NOTICES.md)。
