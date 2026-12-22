# FMEDA workbook

[English](../fmeda.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

`faultgrade gate fmeda` 把 gate-level campaign 的結果轉成試算表，供依 ISO 26262-5 進行失效模式分析（FMEDA）時使用。量測到的數字已經填入。整合設計的人再填入失效率與判斷，各項度量就會由表中的公式算出。

**這是輔助分析用的範本，不是經過認證的 FMEDA。** 它不表示產品達到某個 ASIL，本 repo 也不這麼主張。

```sh
faultgrade gate report --name stl    # campaign 必須完整，見 gate.md
faultgrade gate fmeda --name stl
```

| build 目錄中 `gate/fmeda/` 的檔案 | |
| --- | --- |
| `stl-fmeda.xlsx` | workbook |
| `stl-fmeda.csv` | 量測到的各列，每個 part 一列，供工具使用 |

`stl` 是 campaign 的名稱。workbook 需要 Python 套件 [openpyxl](https://pypi.org/project/openpyxl/)（使用的版本為 3.1）；沒有它時只會產生 CSV 檔。這個步驟不需要 Yosys 或模擬器，只需要 campaign 的 `results.db`、`sites.csv` 與 `waive.csv`。它和報告一樣，會把 waive 清單重新讀入資料庫。

每次執行都會重新產生這兩個檔案，輸入欄位都是空的：已經填寫的 workbook 請另外存放。

檔案中只有公式，沒有計算結果。Excel 與 LibreOffice 開啟時會計算；不會計算的檢視器會顯示空白儲存格。

## 工作表

| 工作表 | |
| --- | --- |
| Read me | 如何填寫，以及各顏色的意義 |
| Inputs | 適用於整個設計的項目：失效率、自我測試的使用方式、各 part 的預設值 |
| Metrics | SPFM、LFM、對 PMHF 的貢獻、ASIL B、C 與 D 的目標值、檢查 |
| Parts | 設計的每個 part 一列，另有一列是暫態 fault |
| Other hardware | 可自由填寫的列：先填設計之外的安全機制，再填其他元件 |
| Instances | 量測到的各列，每個 instance 一列，與 `faultgrade gate report` 相同 |
| Sources | commit、雜湊值、netlist、fault model、未涵蓋的項目、參考資料 |

黃色儲存格是輸入，藍色是量測值，紫色是目標值，白色是計算值。

沒有任何假設會默默帶入。失效率、自我測試何時執行、watchdog、trap handler 與已 waive 的 fault 都沒有預設值：在回答之前，各項度量會顯示 `-`。各種比例則有暫定值（整個設計都與安全相關、沒有 safe 比例、沒有其他機制）。每個輸入都有一個儲存格填寫其來源或理由，留空時該輸入就視為未確認。Metrics 的第一行會說明還缺少多少輸入、有多少未確認。

## Part

一個 part 是 RTL 階層中的一個或多個 instance，列在[設定檔](config.md#gate)的 `[[gate.part]]`；採用第一個相符的 prefix，都不相符的 instance 會歸到名為 `other` 的 part。Parts 工作表依 Instances 工作表第一欄的名稱加總，因此也可以直接在 workbook 中改變劃分方式。

## 公式

對每個 part，λ 以 FIT（每 10^9 小時的失效次數）為單位：

| | |
| --- | --- |
| λ | 設計的失效率 × 該 part 所佔的 cell 比例，或你輸入的面積比例 |
| K | 自我測試的涵蓋率：detected / (faults − waived) |
| λ<sub>SR</sub> | λ × 與安全相關的比例；其餘不列入任何度量 |
| λ<sub>S</sub> | safe：λ<sub>SR</sub> 中已 waive 的部分，加上其餘部分的 safe 比例 |
| λ<sub>D</sub> | λ<sub>SR</sub> − λ<sub>S</sub> |
| λ<sub>SPF</sub>、λ<sub>RF</sub> | λ<sub>D</sub> × (1 − K) × (1 − 其他機制的涵蓋率)：若沒有任何機制涵蓋該 part 則為單點，否則為殘餘 |
| λ<sub>MPF</sub> | λ<sub>D</sub> − λ<sub>SPF</sub> − λ<sub>RF</sub> |
| λ<sub>MPF,L</sub> | latent：只由另一個機制控制，且該機制不會回報的部分 |

對所有 part 合計：

- SPFM = 1 − Σ(λ<sub>SPF</sub> + λ<sub>RF</sub>) / Σλ<sub>SR</sub>
- LFM = 1 − Σλ<sub>MPF,L</sub> / Σ(λ<sub>SR</sub> − λ<sub>SPF</sub> − λ<sub>RF</sub>)

Inputs 中的回答會改變 K，以及它計入哪裡：

- **沒有 watchdog 時**，以 `hang` 或 `abnormal` 結束的 fault 算作未偵測到；**沒有會回報的 trap handler 時**，以 `trap` 結束的 fault 也算作未偵測到。見 [report.md](report.md#各種結果)。
- **已 waive 的 fault 算作 safe fault**，前提是設計的使用方式與分析時相同，也就是分析時的常數在系統中也是常數（設定檔的 `safe_if` 說明這是指什麼）。否則它們會留在 λ<sub>D</sub> 與 K 的分母中，算作未偵測到的 fault。
- **若自我測試沒有在容錯時間區間內執行**，SPFM 中的 K 為 0。若它的執行頻率足以找到 latent fault，例如在啟動時執行，則會改為從 λ<sub>MPF,L</sub> 中扣除其比例。這個比例就是 K，並假設對其他機制所控制的 fault 與對所有 fault 都相同。

其他機制的涵蓋率，要填的是在自我測試未涵蓋的 fault 中所佔的比例，而不是在全部 fault 中的比例。對同一批 fault 的兩個涵蓋率不能直接相乘；兩者重疊多少，要由整合者判斷。

## 這些數字能說明什麼

- **只包含永久性 fault。** campaign 注入的是 stuck-at fault。暫態 fault 在偶爾才執行一次的測試到來之前，不是已經消失，就是已經造成危害。暫態 fault 有自己的一列與自己的 SPFM，其中自我測試不計入任何貢獻。若沒有填入暫態 fault 的失效率，它們就不會出現在任何數字中，工作表也會在數字旁邊註明。
- **比例是近似值。** 它們是在 Yosys 產生的通用 netlist 中所佔的 cell 比例（[gate.md](gate.md#限制)），且把 flip-flop 與 NAND gate 視為相同。若有自己的 netlist，請填入每個 part 的面積。涵蓋率仍是通用 netlist 的。
- **在同一個 part 中，所有接腳 fault 的權重都相同。**
- **safe 比例同樣套用在偵測到與未偵測到的 fault。** 測試沒找到的 fault 很可能更常是無害的，但 workbook 不做此主張。
- **時間區間由你填寫。** campaign 不知道自我測試多久執行一次、系統多久能做出反應，也不知道安全目標容許多久。
- **LFM 需要安全機制的資料。** 安全機制本身的 fault 是 latent fault 的一大部分。只有在 Other hardware 中列出它們，並在 Inputs 中確認已全部列出之後，才會計算 LFM。暫態 fault 不包含在內。
- **PMHF 只是一部分貢獻**：只包含已填入項目的單點與殘餘 fault。兩個 fault 同時發生的部分沒有包含，那需要使用壽命，以及哪個機制保護哪個部分的資訊。這個數字可以說明超出了目標，但絕不能說明達到了目標，而且目標值是針對整個 item 的。
- **沒有失效模式。** campaign 只計算 fault 數量，不說明 fault 對應用程式有什麼影響。Parts 中的對應欄位是空白的。

## 資料來源

撰寫本文時手邊沒有標準本文。定義與目標值來自他人發表的資料；使用前請對照標準確認。目標值是 workbook 中的儲存格，可以修改。

- D. Johansson、P. Karlsson，[Safety mechanisms for random ECU hardware failures in compliance with ISO 26262](https://publications.lib.chalmers.se/records/fulltext/218280/218280.pdf)，Chalmers University of Technology，2015，2.6 節：fault 的分類，以及 SPFM（2.4）、LFM（2.5）與 PMHF（2.6、2.7）的公式，依據 2011 年版。safe fault 在兩項度量的分母中。
- Texas Instruments，[SLOA294A](https://www.ti.com/lit/SLOA294)，表 2-1：目標值。ASIL B、C、D 的 SPFM 為 90、97 與 99 %，LFM 為 60、80 與 90 %，PMHF 為 100、100 與 10 FIT。
- iso26262.academy，[SPFM, LFM and PMHF Calculator](https://iso26262.academy/features/hardware-metrics-calculator)：2018 年版的相同公式與目標值（第 5 部分，公式 C.7 與 C.8，表 4 到 6）；ASIL A 沒有目標值；ASIL B 的目標值，以及 ASIL C 的 LFM，屬於建議值。
- Siemens EDA，[Similar but different – The tale of transient and permanent faults](https://static.sw.cdn.siemens.com/siemens-disw-assets/public/1cJxQvFPDlqp9ZGrEoY3xG/en-US/siemens-eda-wp_similar-but-different-the-tale-of-transient-and-permanent-faults.pdf)：暫態與永久性 fault 的 SPFM 與 PMHF，LFM 只適用於永久性 fault；software test library 幾乎無法涵蓋暫態 fault，或完全無法涵蓋。
