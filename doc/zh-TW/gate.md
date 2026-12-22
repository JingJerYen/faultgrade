# Gate-level flow

[English](../gate.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

這是與 [RTL flow](flow.md) 相同的 campaign，但對象是設計的 gate netlist：fault 位置是 cell 的接腳，而不是 RTL 的 signal。

兩種 flow 並列存在。各有自己的 fault list、模擬器與結果，彼此都不需要對方就能執行。它們共用 testbench、模擬器的主程式、campaign 與報告，因此同一項數字可以互相對照。

| 步驟 | 指令 | 做什麼 | 寫入 build 目錄的 `gate/` |
| --- | --- | --- | --- |
| netlist | `faultgrade gate netlist` | 把設計合成為 gate | `netlist/` |
| fault list | `faultgrade gate faults` | 列出接腳，並切成 group | `faults/` |
| 模擬器 | `faultgrade gate build` | 一個 netlist 原樣，每個 group 一個 | `sim/` |
| campaign | `faultgrade gate campaign` | 每個 fault 執行一次 | `campaign/<name>/results.db` |
| 報告 | `faultgrade gate report` | 各種表格 | |
| workbook | `faultgrade gate fmeda` | 供失效模式分析使用的試算表，見 [fmeda.md](fmeda.md) | `fmeda/` |

`netlist` 與 `faults` 和 `faultgrade rtl waive` 一樣，需要具備 slang frontend 的 Yosys 與 solver。`faultgrade gate <program>` 會執行全部步驟，與 RTL flow 一樣，每個步驟只在必要時執行（[flow.md](flow.md#一次執行所有步驟)）；用來與 netlist 比對的 RTL golden 模擬器會先編譯。程式碼在 `faultgrade/gate`。

這裡作為範例的數字來自 [ibex-stl](https://github.com/JingJerYen/ibex-stl)，也就是給 Ibex RISC-V 核心使用的 software test library；結果見它自己的 [doc/zh-TW/gate.md](https://github.com/JingJerYen/ibex-stl/blob/main/doc/zh-TW/gate.md)。

## 為什麼需要第二種 flow

RTL flow 讓 signal stuck，也就是每個有名稱的 net 與變數的各個 bit。這樣速度快，也貼近原始碼，但有兩件事沒有解決：

- 沒有名稱的邏輯就沒有 fault。`case` 敘述或運算式所轉換成的 gate 與 wire，在 RTL 中沒有對應的 signal。解碼器大多就是這種邏輯。
- fault list 並不等於可能損壞的東西的清單。穿過五個模組的 net 有五個名稱、十個 fault；而被合成移除的 signal 有 fault，背後卻沒有硬體。

netlist 沒有這些問題：每個 gate 只出現一次，且包含全部接腳。它的涵蓋率可以依區塊的組成加權，這正是失效模式分析（FMEDA）所需要的。

撰寫測試時，仍應使用 RTL flow：它的 fault 名稱就是原始碼中的 signal，campaign 的執行次數也不到 gate-level 的一半。

## Netlist

Yosys 讀取與模擬器相同的原始檔，並把設計（`module` 指定的模組）對映到自己的 gate 類型：`$_AND_`、`$_NAND_`、`$_OR_`、`$_NOR_`、`$_XOR_`、`$_XNOR_`、`$_ANDNOT_`、`$_ORNOT_`、`$_NOT_`、`$_MUX_`，`$_DFFE_PN0P_`（上升緣 clock、低位準有效且重設為 0 的 reset、高位準有效的 enable）之類的 flip-flop，以及 latch。沒有使用 cell library，也沒有特定製程：這個 netlist 是任何合成的起點，數字也不會取決於某個無法一併公開的 library。cell 的模擬模型是 Yosys 自己的 `simcells.v`。

**階層保留到最後。** 每個模組各自合成並對映，最後才把設計攤平。因此 cell 會留在它原本所屬的模組 instance，名稱中也帶有該 instance 的路徑。各區塊的涵蓋率就以此為基礎；代價是無法跨模組邊界做最佳化，對 Ibex 而言約多出百分之一的 cell。

**這是合成，不是分析。** 有定義 `SYNTHESIS`，因此只供模擬使用的程式碼（assertion、coverage signal、`$display`）不會出現在 netlist 中。RTL flow 的 fault 分析則保留它們，以便看到與 RTL 模擬器相同的設計。

**狀態機會重新編碼。** Yosys 的 `synth` 會把它們改為 one-hot 編碼。其 fault 是 netlist 的 fault，在 RTL flow 中沒有對應。

**相同的暫存器會合併為一。** 若 RTL 為了分散負載而保留暫存器的副本，合成只會保留其中一個。

**parameter 是固定的。** netlist 使用模組的預設值，testbench 也不設定任何 parameter，見 [testbench.md](testbench.md#受測設計)。

### 是同一個設計嗎？

campaign 開始前，程式會在 RTL 模擬器與 netlist 模擬器上各執行一次。兩者必須以相同的方式、在相同的 cycle 數後結束，且設計的每個輸出在每個 cycle 都相同。這不是等價性的證明，但這正是 campaign 所依賴的等價性：在這個程式上，有 fault 與無 fault 的執行之間若有差異，就是 fault 造成的。

這項檢查需要 RTL flow 的無 fault 模擬器，由 `faultgrade rtl build --golden` 編譯。沒有它，campaign 仍會執行，並說明已跳過這項檢查。

## Fault list

一個 fault 位置就是一個 cell 的一個接腳：每個 gate、flip-flop 與 latch 的每個輸入與輸出，包括 clock 與 reset 接腳。每個接腳有兩個 fault：stuck-at-0 與 stuck-at-1。若使用自訂清單（`[faults]` 的 `list`），則只包含構成清單中 signal 的 cell 的接腳，見 [fault-list.md](fault-list.md)。

位置以 cell 的路徑加上接腳命名：

```
u_dut.u_calc.u_alu.U123.A
u_dut.u_calc.u_mul.count_q_reg[2].D
```

`u_dut` 是 testbench 中的設計，接著是 RTL 的各層 instance。gate 的名稱是 `U` 加上在所屬模組內的編號。flip-flop 以它所保存的暫存器 bit 命名，並加上 `_reg`。若該 bit 在模組中有多個名稱，會採用以 `_q` 結尾的名稱（許多命名慣例以此稱呼 flip-flop 的輸出），並優先選擇不是 port 的名稱。為此，合成會保留 RTL 的名稱，即使是不再有人讀取的 net 也一樣。

- **輸出接腳**就是它所驅動的 net：每個讀取者都會看到 stuck 的值。
- **輸入接腳**只是單一個讀取者：該 cell 會看到 stuck 的值，net 的其他讀取者則不會。
- **設計的 port 不是 fault 位置**，因為驅動它們的東西在設計之外。
- **不做任何合併。** 等價的 fault，例如 AND gate 的某個輸入與輸出都 stuck at 0，全部都在清單中，也全部都會模擬。

`gate/faults/sites.csv` 列出每個位置及其 unit、instance 與模組；`summary.txt` 則是各 unit 的 cell 與 fault 數。

### 沒有影響的 fault

RTL flow 的分析（[flow.md](flow.md#沒有影響的-fault)）本來就在 gate netlist 上運作，因此直接在這個 netlist 上執行。它判斷的是 net；對接腳而言：

- 輸出接腳就是它的 net；
- 若輸入接腳 stuck 在其 net 始終具有的值，就不會改變任何東西（`CONST0`、`CONST1`）。其中大多是模組接到常數的接腳，若能跨邊界最佳化就會移除；
- 其他輸入接腳只能透過自己的 cell 被看到。當該 cell 的輸出是 `UNOBSERVABLE`，或該 cell 的其他接腳使它無法影響輸出時，它就是 `UNOBSERVABLE`：例如 select 為常數的多工器從不選擇的資料輸入；從不載入、或只會載入已有值的 flip-flop 的 data、enable 或 clock 接腳；從不離開 reset 值的 flip-flop 上，stuck 在有效位準的 reset 接腳。

證明某些狀態永遠到不了的分析（[flow.md](flow.md#永遠到不了的狀態)）也會在這個 netlist 上執行，而且在這裡更重要：若暫存器始終維持 reset 值，它的每個接腳都是 fault 位置，在 RTL 中則只有一個 signal。證明的結果在 `gate/faults/proved.txt`。

這樣的暫存器有兩類 fault 會留在清單中：flip-flop 輸出 stuck 在與原本不同的值，以及 reset 接腳 stuck 在無效位準，這會使 flip-flop 停留在它一開始的任何值。

已 waive 的 fault 仍和其他 fault 一樣模擬；若其中任何一個不是無聲地通過，報告就會失敗。

## 模擬器

讓接腳 stuck 的方法是改寫 netlist。每個 group 的 netlist 有兩個向量，group 中每個接腳各佔一個 bit：`sa1`（全 0）與 `sa0_n`（全 1）。每個這樣的接腳會接成

```verilog
(net | sa1[i]) & sa0_n[i]
```

因此 `sa1[i]` 為 1 時接腳為 1，`sa0_n[i]` 為 0 時接腳為 0。

![接成可以 stuck 的接腳](../img/gate-pin.svg)

設計中沒有任何東西驅動這兩個向量。它們可以 force，注入 fault 就是 force 其中一個向量的一個 bit：模擬器對接腳所做的，與它對 RTL signal 所做的完全相同，在執行中的同一時刻進行，檢查方式也相同。`gate/faults/chunks/g000.csv` 說明哪個 bit 對應哪個接腳。

若把 netlist 中的 net 標記為 forceable，就不需要改寫。這種做法試過但沒有採用：net 不等於接腳，而且模型會慢得多。512 個 net 可以 force 時，速度只有上述接法下 512 個接腳的十分之一。

`group_sites` 是每個模擬器的接腳數。以 Ibex 的 56,620 個接腳為例：

| | 每秒 cycles |
| --- | --- |
| RTL，沒有任何可 force 的點 | 2,300,000 |
| netlist 原樣 | 350,000 |
| netlist，512 個接腳可以 stuck | 240,000 |
| netlist，全部接腳可以 stuck | 約 4,000 |

## 執行 campaign

`faultgrade gate campaign` 就是 RTL flow 的 campaign（[flow.md](flow.md#執行-campaign)）：先在原樣的 netlist 上做無 fault 的執行，再在每個 group 的模擬器上做無 fault 的執行且必須相符，然後每個 fault 執行一次。中斷與繼續的方式相同，每次執行也都由程式與 monitor 分別判定。

## 報告

`faultgrade gate report` 會先印出 RTL flow 的報告，讀法見 [report.md](report.md)；其中的 unit 來自 `[[faults.unit]]`。接著是依 instance 分類的表格：

```
By instance of the RTL hierarchy; cells %: its share of all cells
instance              cells  flops  cells %  faults  waived    kept  detected       %
```

| 欄位 | |
| --- | --- |
| `cells`、`flops` | instance 本身的 cell 數，不含其下的 instance；其中 flip-flop 與 latch 的數量 |
| `cells %` | 佔設計全部 cell 的比例 |
| `faults`、`waived`、`kept` | 每個接腳兩個；分析判定沒有影響的；其餘的 |
| `detected`、`%` | 由程式偵測到的，以及佔 `kept` 的比例，與依 unit 分類的表格相同 |

`--blocks-csv <file>` 會把這個表格寫成 CSV。

用於失效模式分析時，一列就是設計的一個部分：`cells %` 用來代替它在失效率中所佔的比例，涵蓋率則是自我測試對它的診斷涵蓋率。這種替代方式把每個 cell 都視為相同。若有 cell library，比例就可以改用面積；這個 flow 沒有 cell library。`faultgrade gate fmeda` 會產生以此為基礎的 workbook，見 [fmeda.md](fmeda.md)。

### 該採用哪個數字

報告給出的是扣除已 waive fault 的涵蓋率。它就是自我測試對永久性 fault 的診斷涵蓋率（DC）應採用的數字：在沒有被證明為無影響的 fault 中，偵測到了多少。既沒有 waive 也沒有偵測到的 fault，不論是否會造成危害，都會拉低它。它的前提是，專案接到常數的部分在系統中也維持不變；以所有 fault 計算的涵蓋率，也就是 `detected` 除以 `faults`，則不需要任何分析。

兩者都不是單點故障度量（single-point fault metric，SPFM）。SPFM 是整個硬體元件的數字：它依失效率為 fault 加權，並計入該元件的每個安全機制，這裡的涵蓋率只是其中一項輸入。

RTL flow 給出低得多的數字時，兩者也不矛盾。RTL 的 fault list 有一部分沒有對應的硬體，或把同一個 net 計算了好幾次；而 netlist 有許多邏輯在 RTL 中沒有對應的 signal。

## 如何檢查這個 flow

使用 ibex-stl 在 Ibex `small` 上的 campaign，共 113,240 個 fault：

- **netlist 與 RTL 比對**，每次 campaign 前都做，如上所述。
- **每個 group 與原樣的 netlist 比對。** 若模擬器在無 fault 時有任何 cycle 不同，就不會使用。實際上沒有這種情況：讓接腳 stuck 的向量在沒有 force 時不會改變任何東西。
- **等價的 fault。** 有些 fault 單從 netlist 的結構就能知道行為必定相同：cell 的輸出與唯一讀取它的 cell 的輸入；AND gate 的輸入 stuck at 0 與輸出 stuck at 0，其他 gate 也有類似情況。兩個以上 fault 構成的這種群組共有 16,113 個。每個群組中的所有執行都在同一個 cycle 結束，結果、signature 與 monitor 的判定也都相同。
- **已 waive 的 fault。** 全部 5,281 個都通過，且核心的輸出都沒有不同。
- **與 RTL flow 比對。** flip-flop 輸出接腳 stuck，就相當於 RTL 中該暫存器 bit 的 fault。這類 fault 有 3,810 個在 RTL 中有對應，除了 32 個以外，兩邊的執行不是相同，就是差異已有解釋；細節見 ibex-stl 的 [doc/zh-TW/gate.md](https://github.com/JingJerYen/ibex-stl/blob/main/doc/zh-TW/gate.md#兩種-flow-的對照)。

## 限制

- **只考慮接腳上的 stuck-at fault，且一次一個。** 不包含 bridging、transition 或 delay fault，也不包含暫態 fault。
- **通用邏輯閘。** cell 的種類、數量以及由此得到的權重，都來自 Yosys 的對映，而不是產品的 netlist。在同一份 RTL 的另一個 netlist 上量測，涵蓋率會不同。
- **fault 在啟動之後才注入**，與 RTL flow 一樣由 testbench 決定時機。因此 reset 接腳 stuck 在無效位準時，在執行中不會有任何作用：fault 出現之前，flip-flop 已經 reset 過了。
- **clock 是理想的。** clock 接腳 stuck 會讓 flip-flop 停止；沒有模擬 glitch。
- **與 RTL 的等價性是以 campaign 程式的模擬來檢查的**，並未證明。
- **最細只到模組 instance。** 在 instance 之內，cell 只有編號，無法對應到原始碼中的位置。
