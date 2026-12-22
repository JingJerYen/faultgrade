# 閱讀報告

[English](../report.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

`faultgrade rtl report` 會印出 campaign 的結果。本頁說明各個表格、每種結果代表自我測試的什麼情況，以及如何進一步查看。內容以 RTL 的 campaign 為準；`faultgrade gate report` 對 gate netlist 的 campaign 印出相同的表格，並多出一個，見 [gate.md](gate.md#報告)。

全文以 [ibex-stl](https://github.com/JingJerYen/ibex-stl) 為例：由九個測試組成的軟體函式庫，在 Ibex 核心本身上執行，核心 config 為 `small`。因此會出現其他設計不一定有的東西：判定自身測試的*程式*，以及 *trap* 與其 handler。這裡的數字是為了示範如何閱讀報告，不是供引用的結果。

## 取得報告

```sh
faultgrade rtl report --name stl                     # 各種表格
faultgrade rtl report --name stl --csv faults.csv    # 另外輸出每個 fault 一列
```

`stl` 是 campaign 的名稱：除非用 `--name` 指定，否則 flow 與 `campaign` 會以程式的檔名命名；`report` 可以接受程式，也可以接受名稱。

報告印出的一切都來自一個 SQLite 檔案，即 build 目錄中的 `campaign/stl/results.db`。後面的查詢直接在它上面執行：

```sh
sqlite3 -header -column build/campaign/stl/results.db
```

| 資料表 | 內容 |
| --- | --- |
| `fault` | 每個 fault 一列：`signal`、`bit`、`sa`（0 或 1）、`module`；它的 unit 來自設定檔 |
| `result` | fault 的結果：`outcome`、`end_result`、`end_cycle`、`value`、`test`、`obs_differs`、`obs_first_diff`、`detail`，以及 monitor 的判定 `monitor` |
| `waive` | 分析判定沒有影響的 fault，附 `reason` |
| `program` | 無 fault 的執行：長度、cycle 上限、monitor 的時間窗 |

## 涵蓋率

```
Campaign stl: 162066 cycles fault-free

Coverage 75.97 %: 28915 of 38061 faults detected (51224 in all, 13163 waived)

unit          faults  waived    kept  detected       %  missed  observed
------------------------------------------------------------------------
fetch           4708     839    3869      2922   75.52     947        99
decode          5282    1145    4137      3657   88.40     480        38
...
top             3938    1348    2590      1039   40.12    1551        59
------------------------------------------------------------------------
total          51224   13163   38061     28915   75.97    9146       294
```

無 fault 執行長度之後的第一行就是答案。涵蓋率是針對未 waive 的 fault 計算的：`faults` 是該 unit 的所有 fault，`waived` 是分析證明沒有影響的 fault（見 [flow.md](flow.md#沒有影響的-fault)），`kept` 是其餘的 fault，`%` 是 `detected` 佔 `kept` 的比例。這就是自我測試對實際存在的邏輯所達到的成果：在這個 config 中，RTL 有相當多 signal 屬於已關閉的功能。沒有 waive 清單時，就沒有 `waived` 與 `kept` 欄，涵蓋率則以所有 fault 計算。

`missed` 是 `kept` 減去 `detected`；`observed` 是其中使設計輸出與無 fault 執行不同的部分：這些 fault 已經影響到設計之外，卻沒有任何機制發現。unit 由設定檔的 `[[faults.unit]]` 決定，以印出報告時的內容為準：更改 unit 不需要重新執行 campaign。

## 各種結果

一次執行有四種算作偵測到的結束方式，否則就是通過。

| 欄位 | 資料庫中的 outcome | 判定依據 |
| --- | --- | --- |
| `sig` | `detected_signature` | 程式回報失敗 |
| `trap` | `detected_trap` | testbench 回報 trap |
| `hang` | `detected_hang` | 在 cycle 上限內沒有結果 |
| `abnormal` | `abnormal_end` | 執行結束，但沒有 testbench 能讀取的結果 |
| `observed` | `undetected_observed` | 程式回報通過，但設計的輸出在某個 cycle 與無 fault 執行不同 |
| `silent` | `undetected_silent` | 程式回報通過，且設計的輸出在每個 cycle 都相同 |

這些機制分開列出，因為它們依賴的條件不同。

**sig** 是自我測試本身的成果。某個測試回傳了通過以外的值：可能是 signature 不同，或 flow counter 顯示它沒有完整執行。測試只在結束時比較一次，因此在長測試中很早就顯現的 fault，也會較晚才回報。這一欄中有少數執行是因為其他原因回報失敗：fault 讓程式走上失敗處理路徑，或 `main` 沒有結果就返回，由啟動碼代為回報。

**trap** 需要會回報 trap 的 handler，這裡的啟動碼就有。`stl_trap`、`stl_irq` 與 `stl_decode` 刻意觸發的 trap 會進入它們自己的 handler，不計入這裡；任何到達啟動碼的 trap 都視為失敗。在依賴這一欄之前，請先查看 cause：

```sql
SELECT value AS mcause, COUNT(*) FROM result
WHERE outcome = 'detected_trap' GROUP BY 1 ORDER BY 2 DESC;
```

cause 1、5 與 7 是 bus error。它們的發生，是因為 fault 讓核心存取了 testbench 的 RAM 與控制區塊以外的位址。若系統使用了更多位址空間，會以錯誤回應的異常存取就比較少，因此這一欄的這個部分取決於記憶體配置。cause 2 是非法指令，由核心內部判定。

**hang** 需要核心外部的 watchdog。testbench 沒有 watchdog：執行達到無 fault 長度的 `hang_factor` 倍（這裡是 2）就會中止。比正常久、但在上限內結束的執行，則依其回報的內容判定。

**abnormal** 是已結束但沒有可讀結果的執行：程式寫出的 status word 不是任何已知的值，或模擬在沒有 status 的情況下停止。回報結果的軟體就在有 fault 的核心上執行，因此回報本身也可能受影響。把它算作偵測到，是假設系統會把正確通過以外的任何情況都視為失敗，見 ibex-stl 的[使用假設](https://github.com/JingJerYen/ibex-stl/blob/main/doc/zh-TW/assumptions.md)。

## 被發現，與看得見

對每次執行都可以問兩個問題，資料庫中都有答案：

- fault **被發現**了嗎？這就是 outcome。
- fault **看得見**嗎：核心的輸出是否在任何 cycle 與無 fault 執行不同？這就是 `obs_differs`，而 `obs_first_diff` 是第一個出現不同的 cycle。輸出包括兩個匯流排 request 及其位址、strobe 與寫入資料，以及狀態輸出。比對精確到 cycle。

```sql
SELECT outcome, SUM(obs_differs = 1) AS differs, SUM(obs_differs = 0) AS same
FROM result GROUP BY outcome;
```

| | 輸出不同 | 輸出相同 |
| --- | ---: | ---: |
| 被發現（`sig`、`trap`、`hang`、`abnormal`） | 28,915 | 0 |
| 通過 | 294（`observed`） | 22,015（`silent`） |

被發現的 fault 必定看得見，因為回報本身就會經過輸出：寫出失敗而不是通過、進入 trap handler，以及執行超過結尾，都會改變核心在匯流排上的動作。因此剩下三種 fault，每一種都說明函式庫的不同情況。

### silent：沒有執行到

程式執行完畢並回報通過，核心之外也沒有任何不同。可能是程式從未使用 fault 所在的邏輯，或用到了但影響在核心內部消失，或這個 fault 根本不可能有影響而分析無法證明。

只要相關邏輯確實可以使用，提高涵蓋率的機會就在這裡：增加會用到它的測試、指令或運算元。之後剩下的，則屬於設定中關閉的功能、debug mode，以及沒有連接任何東西的輸出。先從 fault 所在的位置看起：

```sql
SELECT f.module, COUNT(*) AS silent
FROM result r JOIN fault f ON f.id = r.fault_id
LEFT JOIN waive w ON w.fault_id = f.id
WHERE r.outcome = 'undetected_silent' AND w.fault_id IS NULL
GROUP BY f.module ORDER BY silent DESC;
```

silent 只是針對所執行的程式而言，並不代表這個 fault 在應用中無害。

### observed：執行到了，但沒有檢查

fault 改變了核心輸出上的動作，程式卻仍回報通過。應該優先查看這些 fault：已知其影響會離開核心，卻沒有任何機制抓到。

```sql
SELECT f.signal, f.bit, f.sa, r.end_cycle, r.obs_first_diff
FROM result r JOIN fault f ON f.id = r.fault_id
WHERE r.outcome = 'undetected_observed' ORDER BY f.signal, f.bit;
```

把 `end_cycle` 與無 fault 執行的長度（報告的第一行）比較：

- **長度相同。** 某個結果出錯，或在不同的 cycle 到達，卻沒有摺入 signature。解決方法在測試中：把更多計算結果摺入。這比改善 silent fault 省力，因為相關邏輯已經執行到了。有些 fault 完全無法由軟體偵測：例如 alert 輸出 stuck at 1，系統看得見，但沒有任何指令看得見。
- **長度不同。** fault 改變了程式的執行路徑：漏掉某個測試，或沒有跳到失敗處理路徑，因而提早回報通過。在有 fault 的核心上執行的軟體無法排除這種情況；這正是設計外部 watchdog 的用途。

### 被發現：多晚？

涵蓋率不會說明 fault 何時被發現。`obs_first_diff` 會：它是核心第一次在輸出上出現錯誤的 cycle，`end_cycle` 則是執行結束的 cycle。

```sql
SELECT outcome,
       SUM(end_cycle - obs_first_diff <= 20)               AS at_the_report,
       SUM(end_cycle - obs_first_diff BETWEEN 21 AND 1000) AS within_1000,
       SUM(end_cycle - obs_first_diff > 1000)              AS later
FROM result
WHERE outcome IN ('detected_signature', 'detected_trap', 'abnormal_end')
GROUP BY outcome;
```

| | 回報當下 | 1,000 cycles 以內 | 更晚 |
| --- | ---: | ---: | ---: |
| `sig` | 14,488 | 511 | 4,911 |
| `trap` | 1,312 | 1,017 | 1,017 |
| `abnormal` | 262 | 176 | 152 |

第一欄中唯一不同的就是回報本身：fault 在影響到其他地方之前就被抓到。最後一欄中，核心輸出錯誤已超過 1,000 cycles。對 `sig` 而言，這主要是因為 signature 只在測試結束時比較一次。

## 由 monitor 判定

以上都是由程式判定的結果。模擬器會再判定一次，方式如同位於核心外部、會收到每個測試結果的 monitor：規則見 [testbench.md](testbench.md#monitor)。報告會用一行說明它對相同執行的判定：

```
Monitor:      detects 65 more: 22 count, 33 value, 7 early, 3 late
                count: the program reported a pass before every test had reported
                value: a test's result was not 0, and the program passed all the same
                early: a report sooner than the window allows
                late: a report, or the pass, later than the window allows
                window: 282 to 91098 cycles from one report to the next
```

若它沒有比程式多偵測到任何 fault，則顯示 `detects the same 28915 faults`。程式的通過是 monitor 要求的條件之一，因此程式偵測到的它都會偵測到；若程式偵測到而它卻放行，報告就會指出這是錯誤。

只有 monitor 偵測到的，是那些同時破壞了測試與判定的 fault。它們屬於 `observed` fault：核心的輸出不同，但程式回報通過。

- **count**：程式在第一個測試之後、甚至之前就離開迴圈，在 162,066 cycles 的執行中大約 3,080 cycles 時就回報通過。
- **value**：回報了 0 以外的結果，程式卻仍通過。一種情況是結果的比較與測試一起出錯：ALU 運算的某個 bit stuck 時，九個測試全都回報失敗，程式卻仍回報通過。另一種情況是不再有任何跳躍，程式直接穿過各個呼叫與比較，在開始後約一百個 cycles 到達回報通過的地方。
- **early**：回報集中出現，九個都在約兩百個 cycles 內，或第一個回報來得太早。
- **late**：每個結果都正確，但執行時間比正常多出超過一半。

`result.monitor` 有每個 fault 的判定：

```sql
SELECT monitor, COUNT(*) FROM result GROUP BY 1 ORDER BY 2 DESC;
```

`nopass` 是沒有違反規則、但也沒有出現通過的執行：程式回報了 trap，或什麼都沒回報。

需要注意的是時間窗：時間窗比 campaign 寬的 monitor，抓到的 `early` 與 `late` fault 會比較少。

## 表格下方的各行

```
Detected by:  signature 19910, trap 3346, hang 5069, abnormal end 590
```

偵測到的 fault 各由哪種方式偵測到；沒有偵測到任何 fault 的方式不會列出。它們的價值並不相同：signature 不符是自我測試本身的成果；trap 需要會回報的 handler；hang 需要設計外部的 watchdog；abnormal end 則依賴系統把「準時的正確通過」以外的任何情況都視為失敗。`--csv` 有每個 fault 的結果，各種結果的意義見[各種結果](#各種結果)。

```
Tests:        1: 7082   2: 650   3: 3995   4: 7833   5: 2139   6: 843   7: 276
              8: 38   9: 75   other: 5984
```

依當時正在執行的測試，統計偵測到的 fault。程式會告訴 testbench 接下來要執行哪個測試，並在第一個沒有通過的測試停下，因此 fault 會計入第一個抓到它的測試：越晚執行的測試，分到的只有前面測試剩下的部分。`other` 是還沒有宣告任何測試，或 fault 改變了送出的編號的執行。大多數 hang 都在這裡：fault 一注入核心就停止運作，不能算作任何測試的功勞。

測試以編號顯示，除非設定檔的 [`tests`](config.md#測試名稱) 為它命名。在那裡歸為一組的測試會在此加總；`--csv` 則以各自的名稱列出。

```
Status words: 961 read with one wrong bit: 486 FAIL, 475 TRAP
```

各個 status 值彼此至少有 8 個 bit 不同，testbench 會把與某個值只差一個 bit 的 word 視為該值。這一行說明這種情況發生了幾次。實際寫入的 word 在 `result.detail` 中。

```
Waived:       11359 CONST0, 127 CONST1, 1677 UNOBSERVABLE; all 13163 passed silently, as the analysis says
```

已 waive 的 fault 仍和其他 fault 一樣注入，每個都必須得到 `silent`；若有一個不是，就與分析矛盾，會列為錯誤，並使報告以失敗結束。

```
Missed and observed: these reached the outputs of the design undetected
  u_core.u_top.instr_addr_o[0] SA1  top         from cycle 75
  ...
  ... and 284 more: `faultgrade rtl report --csv faults.csv` lists every fault
```

前十個 `observed` fault，以及輸出第一次不同的 cycle：要改善自我測試時，應優先查看這些 fault。只有一個 bit 的 signal 會省略索引。

## 不完整的 campaign

fault 可能沒有結果：campaign 被中斷或只執行某些 group、模擬器的行為與無 fault 時不同而沒有使用、執行以模擬錯誤結束，或 fault 無法注入。

這種 fault 仍留在分母中，算作未偵測到。因此部分出錯的 campaign 只可能低估涵蓋率，絕不會高估。報告會在涵蓋率之前說明這一點，加上 `no result` 欄，並以失敗結束：

```
WARNING: 1316 faults have no result (1316 not run). They count as not
detected: the coverage below is a lower bound.
```

重新執行 `faultgrade rtl`，它會編譯缺少的部分，並只執行沒有結果的 fault。

## 查看單一 fault

每個 fault 都可以手動重新執行。從 `faultgrade rtl report --csv` 的 `group` 欄取得模擬器（即該 signal 在目前切分的 fault list 中的位置），再把 fault 交給它：

```sh
build/sim/c36/Vfaultgrade +program=stl.vmem --quiet \
    --obs-ref build/campaign/stl/golden.obs \
    --inject-signal 'u_core.u_top.gen_regfile_ff.register_file_i.g_plain_rf.g_rf_flops[15].rf_reg_q' \
    --inject-bit 0 --inject-type 0
```

```
FG INJECT cycle=74 signal=... bit=0 sa=0
FG TEST cycle=3072 test=1 value=0xa24fcfec
FG END cycle=3084 result=FAIL test=1 value=0xa24fcfec obs_hash=... obs=differs obs_first_diff=3072
```

`FG TEST` 是測試的回傳值：0 表示通過，否則顯示哪些 bit 不同。各行的說明見 [testbench.md](testbench.md#執行時印出的內容)。

## 這些數字沒有說明的事

- 它們針對的是 RTL signal，而不是 netlist 的 gate。gate-level flow 對同一個程式有自己的數字，而且較高；兩者不同的原因見 [gate.md](gate.md#該採用哪個數字)。
- `trap` 取決於記憶體配置，`hang` 與 `abnormal` 取決於核心外部的 watchdog。只有 `sig` 完全來自自我測試。
- monitor 的數字來自本身沒有 fault 的模型，並使用 campaign 給它的時間窗。
- 算作偵測到的 fault，可能在很久以前就已經看得見，見上文。
- waive fault 的分析是保守的，因此 silent fault 中仍有一些其實沒有影響。
