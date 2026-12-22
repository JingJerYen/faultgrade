# 自訂 fault list

[English](../fault-list.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

預設情況下，`scope` 之下每個 signal 的每個 bit 都在 fault list 中，只扣除符合 `exclude` 的部分。自訂清單則指定要計入哪些 fault：例如設計中某個部分的 fault、安全分析認為重要的 fault，或某次 campaign 沒偵測到、想用別的程式再試的 fault。只有這些 fault 會被模擬，涵蓋率也只針對它們計算。

```toml
[faults]
list = "safety-faults.csv"
```

清單列的是 RTL fault；gate-level flow 則採用構成清單中 signal 的 cell（[在 gate-level flow 中](#在-gate-level-flow-中)）。

## 檔案格式

有標題列的 CSV 檔。`signal` 是必要欄位；`bit` 與 `sa` 選用，其他欄位一律忽略，因此報告輸出的 CSV 可以直接使用，或刪掉不要的列之後使用。

```csv
signal,bit,sa
u_dut.u_calc.mul_busy_q,,
u_dut.u_calc.regs_q[3],7,1
u_dut.u_calc.u_alu.*,,
```

| 欄位 | |
| --- | --- |
| `signal` | testbench 之下的路徑，寫法與報告相同：陣列的元素寫成 `u_dut.u_calc.regs_q[3]`。`*` 與 `?` 分別比對任意字元與單一字元；中括號是索引，不是樣式 |
| `bit` | signal 的某一個 bit；留空表示每個 bit |
| `sa` | `0` 或 `1`；留空表示兩者 |

若某列的 signal 是 instance 後面接 `.*`，例如 `u_dut.u_calc.u_alu.*`，就代表整個 instance：它之下的每個 signal，在 gate-level flow 中則是它之下的每個 cell。

以 `#` 開頭的行是註解。同一個 fault 出現在多列時只計算一次。

每一列都必須對應到完整清單（也就是沒有 `list` 時的清單）中的至少一個 fault。沒有對應到任何 fault 的列會報錯，並說明是哪一列以及原因：沒有這個 signal、沒有這個 bit，或該 signal 被 `exclude` 排除或無法 force。不會有任何東西被默默略過。

## 各步驟

| 步驟 | 使用清單時 |
| --- | --- |
| fault list | 照常列出每個 signal，用它們檢查清單，並只把清單中的 signal 切成 group。`141 of 880 faults, in safety-faults.csv; 1 group` |
| 分析 | 照舊為選用。只看清單中的 fault：其中是否有沒有影響的 |
| 模擬器 | 每個 group 一個：只包含有清單中 signal 的 group |
| campaign | 執行清單中的 fault |
| 報告 | 針對清單中 fault 的涵蓋率；第一行會指出清單：`Fault list: safety-faults.csv, 138 of 880 faults` |

group 照舊以完整的變數為單位：即使清單中只有 signal 的一個 bit，模擬器仍能 force 它的每個 bit，但只會執行那一個。

清單和原始檔一樣，是 fault list 的輸入：清單內容改變時，fault list 就會過期，flow 會重新產生它，並重新執行以舊清單做的 campaign。

分析與清單回答的是不同的問題：清單決定哪些 fault 要計入，分析則找出其中哪些不可能有影響。兩者並用時，涵蓋率針對清單中未 waive 的 fault 計算。

## 在 gate-level flow 中

netlist 照舊由整個設計產生，其 fault list 則由 RTL 清單推得：對清單中每個 signal 的每個 bit，取構成它的 cell 的接腳。`sa` 欄在這裡沒有意義，因為接腳上的 stuck-at 經過 cell 後不一定維持相同的值，因此每個接腳的兩個 fault 都會計入。

若 signal 是 port、暫存器，或沒有被 Yosys 合併掉的 wire，就會在 netlist 中保留名稱；在範例中，48 個 signal 有 45 個是如此。對這樣的 bit，找出構成它的 cell 的方法，是從它的 net 往回走，經過驅動它的 cell，直到遇到有自己名稱的 net 為止：port、暫存器或其他 signal。經過 flip-flop 時，會從它的 data 與 enable 輸入繼續往回；不追蹤 clock、reset 與 set。以範例 `calc.sv` 中的 `mul_busy_q` 為例：

```systemverilog
assign mul_start  = cmd_valid_i & mul & ~mul_busy_q;   // mul: cmd_i[30:28] decoded
mul_busy_q <= mul_start | (mul_busy_q & ~mul_done);
```

```
 cmd_i[30] ─┐
 cmd_i[29] ─┴ U4 AND ─┐
 cmd_i[28] ────────── U8 ANDNOT ─┐
 cmd_valid_i ─────────────────── U167 AND ─┐
 mul_done ── U0 NOT ──────────────────────── U196 MUX ── D ┤U274 DFF├ Q ══ mul_busy_q ══╦═► U168.B
                                               ▲ S                                     ╚═► U196.S
                                               └──────────── mul_busy_q ───────────────┘
```

U274、U196、U0、U167、U8 與 U4 這六個 cell，連同它們的 19 個接腳，就是構成 `mul_busy_q` 的部分：其中任何一處的 fault 都可能使它出錯。`mul` 沒有自己的 net，但它的 cell U4 與 U8 包含在其中。往回走到 `cmd_i`、`cmd_valid_i` 與 `mul_done` 為止，因為它們有自己的名稱。

一個 cell 可能構成清單中的多個 signal，但只會計入一次。構成一個 bit 的 cell 可能很多：ALU 結果的 bit 0 會因為飽和運算而取決於兩個運算元的每個 bit，共有 89 個 cell，佔了 ALU 的大部分。`build/gate/faults/from-list.csv` 列出每個 bit 的 cell 與接腳，`faultgrade gate faults` 則會指出 cell 最多的 bit。以下是清單列有 `mul_busy_q`、`mul`、ALU `result_o` 的 bit 0、`regs_q[3]` 的 bit 7 與 instance `u_mul` 時的輸出：

```
safety-faults.csv: 4 signals, 3 of them in the netlist and 1 instance; 318 of the 930 cells
  not in the netlist: u_dut.u_calc.mul
  most cells: u_dut.u_calc.u_alu.result_o[0] 89, u_dut.u_calc.regs_q[3][7] 7, u_dut.u_calc.mul_busy_q[0] 6
  the cells of each bit: build/gate/faults/from-list.csv
```

清單中的 signal 若沒有以自己名稱命名的 net，就不會產生任何 fault：只會像上面那樣指出它的名稱，不會另外尋找替代的東西。

指定 instance 的列會計入該 instance 之下的每個 cell，而且只有這些：產生該 instance 輸入的邏輯位於它之外，不會計入。

不接受 netlist 接腳的清單。這份 netlist 是 faultgrade 自己產生的，使用 Yosys 的通用邏輯閘，名稱如 `U274`：其他工具針對其他 netlist（例如使用 cell library 的 netlist）產生的清單，無法與它對應。

## FMEDA workbook

照常以現有的 fault 產生。其中的 fault model 會說明這些 fault 的來源：`SA0 and SA1 on every pin of the cells that make the signals of safety-faults.csv`。

## 尚未支援

- 如上所述，netlist 接腳的清單。
- 把其他工具的分類（例如它判定為 safe 的 fault）直接當作已 waive。
