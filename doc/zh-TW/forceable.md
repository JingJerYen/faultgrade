# Verilator 如何 force 一個 signal

[English](../forceable.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

campaign 透過 VPI force 某個 signal 的一個 bit，以注入 stuck-at fault。只有同一個 group 的 signal 會標記為 `forceable`；模型的其餘部分都交給 Verilator 的最佳化處理，它可能會把這些部分與驅動它們的邏輯合併。本頁以一個小型設計說明為什麼這樣是安全的：不論周圍有多少邏輯被合併，force 在某個 signal 上的 fault 只會影響讀取該 signal 的地方，不會影響它的上游。

以下內容都以 Verilator 5.052 與 `-O3` 執行。

## 小型設計

`c` 由 `b` 驅動，`b` 由 `a` 驅動。讀取 `c` 的有一個程序區塊、一個輸出，以及往下兩層階層中的一條 wire 與一個 flip-flop。

```systemverilog
module leaf(input logic clk, input logic x, output logic y, output logic q);
  assign y = x;
  always_ff @(posedge clk) q <= x;
endmodule

module mid(input logic clk, input logic x, output logic y, output logic q);
  leaf u_leaf(.clk, .x, .y, .q);
endmodule

module top(input logic clk, input logic in,
           output logic a_o, output logic b_o, output logic c_o,
           output logic y_o, output logic q_o);
  logic a, b, c, d;
  assign a = in;
  assign b = a;
  assign c = b;
  always_comb d = c;
  assign a_o = a;
  assign b_o = b;
  assign c_o = d;
  mid u_mid(.clk, .x(c), .y(y_o), .q(q_o));
endmodule
```

每個 signal 各編譯一個模型，其中只有該 signal 可以 force，與 group 的編譯方式相同：

```
`verilator_config
public_flat_rw -module "top" -var "c"
forceable      -module "top" -var "c"
```

一個小型 driver 把 `in` 固定為 0，透過 VPI 把 signal force 為 1，執行兩個 clock cycle，再印出每個讀取者看到的值：

```cpp
#include "Vtop.h"
#include "verilated.h"
#include "verilated_vpi.h"
#include <cstdio>

int main(int argc, char** argv) {
  Verilated::commandArgs(argc, argv);
  Vtop t;
  t.in = 0;
  t.clk = 0;
  t.eval();
  vpiHandle h = vpi_handle_by_name((PLI_BYTE8*)argv[1], nullptr);
  s_vpi_value v;
  v.format = vpiIntVal;
  v.value.integer = 1;
  vpi_put_value(h, &v, nullptr, vpiForceFlag);
  for (int i = 0; i < 4; i++) { t.clk = !t.clk; t.eval(); }
  std::printf("force %-22s a=%d b=%d c=%d leaf.y=%d leaf.q=%d\n", argv[1],
              t.a_o, t.b_o, t.c_o, t.y_o, t.q_o);
}
```

```sh
verilator --cc --exe --build -O3 --vpi --top-module top -Mdir obj_c c.vlt top.sv main.cpp
obj_c/Vtop TOP.top.c
```

## 讀取者看到什麼

| force 為 1 | a | b | c（`c_o`，經過 `d`） | leaf.y | leaf.q |
| --- | --- | --- | --- | --- | --- |
| `a` | 1 | 1 | 1 | 1 | 1 |
| `b` | 0 | 1 | 1 | 1 | 1 |
| `c` | 0 | 0 | 1 | 1 | 1 |
| `d` | 0 | 0 | 1 | 0 | 0 |
| `u_mid.x` | 0 | 0 | 0 | 1 | 1 |
| `u_mid.u_leaf.x` | 0 | 0 | 0 | 1 | 1 |

在每一列中，改變的都是被 force 的 signal 以及它所驅動的部分，上游則完全沒有改變。

## 原因：force 的改寫早於任何最佳化

`forceable` 不會覆寫 signal。Verilator 會在它旁邊加入三個變數，並把對該 signal 的每次讀取都改為讀取一個新變數。在 `c` 可以 force 的模型中：

| 變數 | 內容 |
| --- | --- |
| `c` | driver 給它的值，與沒有 force 時相同 |
| `c__VforceEn` | 哪些 bit 被 force |
| `c__VforceVal` | force 成什麼值 |
| `c__VforceRd` | `c` 的每個讀取者所讀到的值：`(c__VforceEn & c__VforceVal) \| (~c__VforceEn & c)` |

使用 `vpiForceFlag` 的 VPI force 只會設定 `c__VforceEn` 與 `c__VforceVal` 的 bit。由於讀取值是逐 bit 計算的，force 一個 bit 時，其他 bit 仍然跟隨 driver。

Verilator 處理的順序很重要。使用 `--dump-tree` 時，它會在每個 pass 之後把內部的 tree 寫入檔案，並依執行順序編號，因此可以直接看到順序，而不必假設：

```sh
verilator --cc -O3 --vpi --top-module top --dump-tree -Mdir dump_c c.vlt top.sv
ls dump_c/*.tree
for f in dump_c/Vtop_054_force.tree dump_c/Vtop_055_dfg-optimize.tree; do
  echo "$f"; grep -oE 'top__DOT__[a-d](__VforceRd)? \[(LV|RV)\]' "$f" | sort | uniq -c
done
```

每一行計算某個變數在 tree 中被寫入（`[LV]`）或讀取（`[RV]`）的次數：

```
dump_c/Vtop_054_force.tree
      1 top__DOT__a [LV]
      2 top__DOT__a [RV]
      1 top__DOT__b [LV]
      2 top__DOT__b [RV]
      1 top__DOT__c [LV]
      6 top__DOT__c [RV]
      3 top__DOT__c__VforceRd [LV]
      5 top__DOT__c__VforceRd [RV]
      1 top__DOT__d [LV]
      1 top__DOT__d [RV]
dump_c/Vtop_055_dfg-optimize.tree
      1 top__DOT__c [LV]
      6 top__DOT__c [RV]
      3 top__DOT__c__VforceRd [LV]
      3 top__DOT__c__VforceRd [RV]
```

剩下的每個對 `c` 的讀取，都在 Verilator 為 force 加入的邏輯中：對 `c__VforceRd` 的指定，以及它自己的另一個輔助變數 `c__VforceRHS0__TOP`。沒有其他讀取者仍在讀 `c`。pass 的編號與名稱是 Verilator 5.052 的，在其他版本可能不同。綜合來看：

| pass | 之後的 tree |
| --- | --- |
| `054_force` | `a`、`b`、`c` 與 `d` 仍是各自獨立的變數。對 `c` 的每次讀取都已改為讀取 `c__VforceRd`；對 `a` 與 `b` 的讀取沒有改變。 |
| `055_dfg-optimize` | `a` 與 `b` 消失了。它們的讀取者改讀 `in`，`c` 本身也由 `in` 指定。`c__VforceRd` 仍然存在，`c` 的讀取者仍讀取它。 |

因此合併確實發生了：`a`、`b` 與 `c` 的驅動值全都變成 `in`。被合併的是 force 之前的值。最佳化只能用始終相等的運算式互相取代；而 `c__VforceRd` 只有在 force 關閉時才等於 `in`，所以絕不會讓 `a` 的讀取者改讀它。產生的 C++ 可以看到結果：

```cpp
vlSelfRef.a_o = vlSelfRef.in;                     // readers of a
vlSelfRef.b_o = vlSelfRef.in;                     // readers of b
vlSelfRef.top__DOT__c = vlSelfRef.in;             // c as driven
vlSelfRef.top__DOT__c__VforceRd = ...;            // c as read, see above
vlSelfRef.c_o = vlSelfRef.top__DOT__c__VforceRd;  // readers of c
vlSelfRef.y_o = vlSelfRef.top__DOT__c__VforceRd;
vlSelfRef.q_o = vlSelfRef.top__DOT__c__VforceRd;
```

SystemVerilog 的 `force` 也是這樣運作：在 release 之前，被 force 的變數的每個讀取者都會看到 force 的值，而它的 driver 仍持續計算原本應有的值。

## Flow 所依賴的條件

- **`forceable` 旁邊的 `public_flat_rw`。** 它讓被 force 的變數本身不會被最佳化移除；沒有它，VPI 就找不到該 signal。
- **Verilator 的最佳化是正確的。** 若把不相等的兩個東西合併，那就是 bug，不只影響 force 的模擬，也會破壞無 fault 的模擬。上述的 pass 順序是在這個小型設計上觀察到的，不是從 Verilator 的原始碼讀出來的。
- **每次執行都做讀回檢查。** force 之後，driver 會讀回 `x__VforceEn` 與該 signal；除非剛好只有預定的 bit 被 force 且讀到 stuck 的值，否則就中止執行（`not_injectable`）。

## 對 fault list 的兩個影響

- **在同一個程序區塊中先寫入、再讀取的變數。** 對它的每次讀取都會變成讀取 force 的值，包括該區塊中對最後一次指定之前的中間值的讀取。合成後的 netlist 對這個中間值有獨立的 wire，不會呈現這條路徑，因此 fault 分析絕不會把這種變數上的 fault 判定為不可觀察（`faultgrade/enumerate.py` 中的 `readback`）。
- **同一條 wire 有多個名稱。** 上述的 `a`、`b` 與 `c` 是三個 fault 位置，而且並不等價：force `a` 會影響 `a` 所驅動的一切，force `c` 只影響 `c` 所驅動的部分。在 gate netlist 中，它們是同一個 net、一對 fault，這也是 RTL 與 gate-level 的 fault 數量不同的原因之一。
