# 設定檔

[English](../config.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

每個專案有一個檔案 `faultgrade.toml`，可用 `-c` 指定別的檔案。檔案中的路徑都以該檔案的位置為基準。路徑或文字中的 `${NAME}` 會換成環境變數的值，若沒有該變數就會報錯。使用這裡沒有列出的欄位也會報錯。

與機器相關的設定不放在這裡：工具用環境變數 `VERILATOR`、`YOSYS` 與 `SAT_SOLVER` 指定，所有產物的目錄用 `--build-dir` 指定（預設為檔案旁邊的 `build`）。

## `[design]`

| 欄位 | |
| --- | --- |
| `files` | 設計的原始檔 |
| `flist` | 列出更多原始檔的 file list，見下方；兩者至少要有一個 |
| `testbench` | testbench 的原始檔，見 [testbench.md](testbench.md) |
| `top` | testbench 的模組 |
| `module` | 受測設計的模組 |
| `instance` | 該模組在 testbench 中的 instance 路徑 |
| `scope` | 這個 instance 之下的每個 signal 都是 RTL flow 的 fault 位置；預設為 `instance` |
| `defines` | 巨集，寫成 `NAME` 或 `NAME=VALUE`；命令列的 `-D` 會附加上去 |
| `verilator_flags` | 傳給 Verilator 的其他選項 |
| `[[design.rewrite]]` | 修正 Yosys frontend 無法接受的檔案 |

rewrite 有 `file`、`find` 與 `replace`：在檔案中只出現一次的文字，以及要換成的內容。它只套用在給 Yosys 使用的副本上。原始檔不會更動，模擬器也直接使用原始檔編譯。

### File list

Verilator、Yosys 與 pyslang 讀取相同的原始檔。因此 file list 由 faultgrade 讀取，再把相同的絕對路徑交給三者。它可以包含

| | |
| --- | --- |
| `path/file.sv` | 原始檔；package 要放在使用它的檔案之前 |
| `+incdir+dir` | include 檔案的目錄 |
| `-y dir`、`+libext+.sv` | 依名稱尋找模組的目錄，以及檔案的副檔名 |
| `-v file` | 在其中尋找模組的檔案 |
| `+define+NAME=VALUE` | 巨集 |
| `-f file`、`-F file` | 另一個 file list |
| `//`、`#` | 註解 |

路徑以所在的 file list 為基準。

## `[faults]`

| 欄位 | |
| --- | --- |
| `exclude` | 不列入 RTL fault list 的 signal：對 testbench 之下的路徑做比對的樣式，例如 `"*.unused_*"` |
| `list` | 列出要計入哪些 fault 的 CSV 檔，取代全部的 fault；兩種 flow 都會使用。見 [fault-list.md](fault-list.md) |
| `group_signals` | 每個模擬器的 signal 數，預設 50。signal 越多，模擬器越慢 |
| `[[faults.unit]]` | `name` 與 `prefix`（清單）：fault 在表格中歸在哪個 unit 之下。採用第一個有 prefix 與路徑開頭相符的 unit；都不符合時歸在 `other` |

兩種 flow 都使用 unit。unit 可以隨時修改：報告直接採用設定檔目前的內容，不需要重新執行 campaign。

## `[gate]`

| 欄位 | |
| --- | --- |
| `group_sites` | 每個模擬器的接腳數，預設 512 |
| `[[gate.part]]` | `name`、`function` 與 `prefix`：[FMEDA workbook](fmeda.md) 中的一列。採用第一個有 prefix 與 instance 路徑開頭相符的 part |

## `[campaign]`

| 欄位 | |
| --- | --- |
| `programs` | 沒有指定程式時，`faultgrade rtl` 與 `faultgrade gate` 以及它們的 `campaign` 與 `report` 所使用的程式；內容是 testbench 以 `+program=` 取得的檔案路徑。選用，faultgrade 不會產生這些檔案 |
| `tests` | 說明程式中各測試編號代表什麼的 CSV 檔，見[下方](#測試名稱)。選用；沒有時報告會顯示編號 |
| `hang_factor` | 執行時間超過無 fault 時的這個倍數再加 1,000 cycles，就視為 hang 而停止；預設 2.0 |
| `wall_timeout` | 一次執行的時間上限（秒）；預設 120 |
| `monitor_window` | 兩個數字，預設 `[0.5, 1.5]`：[monitor](testbench.md#monitor) 的時間窗，下限是無 fault 執行中兩次回報之間最短時間乘上第一個數字，上限是最長時間乘上第二個數字 |

### 測試名稱

程式以編號回報測試。`tests` 指定一個檔案，為這些編號命名：

```
id,name,group
512,alu_0,alu
513,alu_1,alu
768,mul,
```

| 欄位 | |
| --- | --- |
| `id` | 程式回報的編號，十進位或 `0x...` |
| `name` | 報告的 `--csv` 為它寫出的名稱 |
| `group` | 報告的測試表格把它歸在哪個名稱之下：同一 group 的測試會加總。選用，留空時使用 name |

以 `#` 開頭的行會略過。沒有對應列的編號會維持為編號。這個檔案在產生報告時才讀取，因此可以在 campaign 之後才撰寫。若程式的編號有變，舊 campaign 的報告就會顯示錯誤的名稱。

## `[fmeda]`

給 [workbook](fmeda.md) 使用的文字，全部選用。

| 欄位 | |
| --- | --- |
| `title` | workbook 的主題 |
| `safe_if` | 系統必須滿足什麼條件，沒有影響的 fault 才算 safe |
| `not_covered` | 清單：在這個專案中，數字還有哪些沒有涵蓋 |
| `[[fmeda.source]]` | 說明數字來源的一列：`name`，加上 `text` 或 `git` 其中之一；`git` 是一個 checkout，會寫下它的 commit |
