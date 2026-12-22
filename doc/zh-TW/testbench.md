# Testbench

[English](../testbench.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

testbench 為設計提供可以執行的環境、執行自我測試，並回報結果。其餘的工作都由每個模擬器共用的主程式 `faultgrade/sim/driver.cpp` 負責：clock 與 reset、fault，以及與無 fault 執行的比對。專案不需要撰寫任何 C++。

![driver 與 testbench 各自負責什麼](../img/simulator.svg)

driver 提供 clock 與 reset 給 testbench，並透過 VPI 把 fault 直接 force 到設計中。testbench 每個 cycle 都回傳 `obs_o`，並呼叫 `faultgrade_pkg` 的函式回報自我測試的進展。driver 把這些全部印成 `FG` 開頭的行，由 campaign 讀取。

[example/tb/tb.sv](../../example/tb/tb.sv) 是完整的範例。`faultgrade init` 會產生一個起步用的 testbench，除了自我測試之外，下列內容都已具備：設計的每個輸入都驅動為 0、每個輸出都在 `obs_o` 中，並在 reset 後 100 cycles 回報通過。

## Port

```systemverilog
module tb
  import faultgrade_pkg::*;
(
  input  logic         clk_i,
  input  logic         rst_ni,
  output logic [N-1:0] obs_o
);
```

模組可以任意命名；port 的名稱固定，也沒有其他 port。

**`clk_i`、`rst_ni`。** reset 為低位準有效，持續四個 clock cycle。它一開始是高位準，之後才下降，因此即使設計在 reset 期間會關閉自己的 clock，使用非同步 reset 的 flip-flop 也能得到所需的邊緣。

**`obs_o`** 包含設計周圍的環境能看到的一切，寬度不限。每個 cycle 在上升緣之前，會與無 fault 的執行比對一次。不論自我測試得出什麼結論，都能藉此知道 fault 是否到達設計的邊界。這相當於兩份硬體做 lockstep 時所做的比對。

在某個 cycle 中沒有人讀取的內容必須遮罩掉：沒有 request 時的位址、沒有 valid 時的資料。否則沒有人看得到的差異，也會算成有人看得到。

## 受測設計

testbench 中有一個受測設計模組的 instance，gate-level flow 會把 netlist 放在它的位置。因此

- 這個 instance 不設定任何 parameter。netlist 是用預設值產生的；若要設定 parameter，請在設計外面包一個小模組；
- testbench 中不能引用這個 instance 內部的任何 signal；
- testbench 的檔案必須能獨立使用。它與設計共用的 package，要同時列在 `testbench` 與設計的檔案中。

那個模組也適合用來把從不改變的輸入接到常數。分析沒有影響的 fault 時，會把該模組當作整個世界：在那裡接到常數的輸入就是常數，作為 port 的輸入可以是任何行為，而只有作為輸出的東西才看得到。

## 回報

`faultgrade_pkg` 會與每個 testbench 一起編譯。它的函式要在 clocked 區塊中、於 `clk_i` 的上升緣呼叫：

| 函式 | |
| --- | --- |
| `faultgrade_status(word)` | 下列值之一 |
| `faultgrade_test(id)` | 下一個結果所屬的測試：各測試有自己的編號，不能為 0 |
| `faultgrade_result(value)` | 該測試的結果，0 表示通過 |
| `faultgrade_value(value)` | 與結果一起保留的 word，例如 signature 或 trap 的 cause |
| `faultgrade_char(code)` | 程式輸出的一個字元 |
| `faultgrade_stop()` | 結束執行；若沒有回報 status，就沒有結果 |

| status | |
| --- | --- |
| `StatusInject` | 從這裡開始可以注入 fault |
| `StatusPass` | 自我測試通過；結束執行 |
| `StatusFail` | 自我測試發現問題；結束執行 |
| `StatusTrap` | 設計自己發出錯誤，例如非預期的 trap；結束執行 |

在每個 cycle 中，driver 會先在 clock 為低位準時改變兩個邊緣之間應改變的內容，再把 clock 拉高：

![一個 clock cycle](../img/cycle.svg)

因此在上升緣做的回報，會在下一個 cycle 生效：fault 在 `StatusInject` 之後一個 cycle 注入，而回報通過或失敗的那個 cycle 就是執行的最後一個 cycle。

一次執行必須有 `StatusInject`，以及另外三者之一。測試與其結果是選用的；沒有它們，就沒有依測試分類的表格，也沒有 [monitor](#monitor)。

這些 status 都是 ASCII word，任兩個至少有 8 個 bit 不同。若設計是執行自身自我測試的處理器，這個 word 就來自帶有 fault 的硬體，存放它的暫存器或輸出途中的某個 bit stuck，只會改變一個 bit。因此與某個值只差一個 bit 的 word，會視為該值。其他任何 word 都會以 `BADSTATUS` 結束執行。軟體可以直接使用 [faultgrade_pkg.sv](../../faultgrade/sim/faultgrade_pkg.sv) 中的值。

## 程式

`faultgrade rtl <program>` 會以 `+program=<file>` 把檔案交給 testbench。檔案內容由 testbench 決定：記憶體映像、圖樣清單或亂數種子都可以。campaign 只保存它的雜湊值。

若 testbench 本身就包含測試，就不需要程式。沒有指定程式，設定檔中也沒有列出時，`faultgrade rtl` 會在沒有 `+program=` 的情況下執行，campaign 名稱為 `selftest`。

```systemverilog
initial begin
  string file;
  if ($value$plusargs("program=%s", file)) $readmemh(file, mem);
end
```

## 執行時印出的內容

模擬器是獨立的程式，可以手動執行：`build/sim/golden/Vfaultgrade +program=<file>`；`--help` 會列出選項。與執行有關的每一行都以 `FG` 開頭，接著是事件與 `key=value` 欄位：

```
FG ARMED cycle=0 signal=u_dut.u_calc.u_mul.count_q bit=2 sa=1
FG INJECT cycle=5 signal=u_dut.u_calc.u_mul.count_q bit=2 sa=1
FG TEST cycle=38 test=1 value=0x00000000
FG TEST cycle=140 test=2 value=0x00000000
FG TEST cycle=193 test=3 value=0x01008006
FG END cycle=194 result=FAIL test=3 value=0xfac2f27d monitor=value obs_hash=0xa882696e7ca1c371 obs=differs obs_first_diff=155
```

`result` 是 `PASS`、`FAIL`、`TRAP`、`TIMEOUT`（達到 cycle 上限）、`BADSTATUS` 或 `STOPPED`（執行結束時沒有 status）。

同一次執行的逐 cycle 情形：

![上述執行的時間軸](../img/run.svg)

## Monitor

`result` 是自我測試的說法。若自我測試是在設計本身上執行的軟體，讓測試出錯的 fault 也可能讓結果的比較出錯，或讓程式越過各測試，直接跳到回報通過的地方。

系統可以把判定交給 fault 影響不到的東西：會收到每個結果並加以檢查的 watchdog 或 monitor。模擬器中有一個這樣的模型。它對 testbench 沒有額外要求：只觀察本來就會做的回報，並且只有在符合以下全部條件時才算通過：

- 清單中的每個測試都依清單順序回報一次；
- 每個結果都是 0；
- 每次回報與前一次（第一次則是與 reset）相隔的時間，不早於下限、也不晚於上限；
- 之後回報通過，且與最後一個結果相隔不超過上限。

執行本身不會因此改變，仍依自我測試的方式結束。monitor 的判定是 `END` 行中的另一個欄位：

| `monitor=` | |
| --- | --- |
| `pass` | 符合以上全部條件 |
| `value` | 有結果不是 0 |
| `order` | 測試順序錯誤、重複，或多出一個 |
| `count` | 還有測試沒有回報就回報通過 |
| `early`、`late` | 回報或通過落在時間窗之外 |
| `nopass` | 沒有違反規則，但也沒有通過：回報了失敗或 trap，或什麼都沒回報 |

清單與時間窗是模擬器的選項（`--monitor-tests`、`--monitor-min`、`--monitor-max`）。campaign 會依無 fault 的執行設定它們，見 [flow.md](flow.md#執行-campaign)。
