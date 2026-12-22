# faultgrade

[English](README.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

<img src="doc/img/logo.svg" alt="" width="96" align="right">

量測自我測試（self-test）能偵測到多少 stuck-at fault。每個 fault 都在模擬中逐一注入並記錄結果；報告會說明偵測到的比例、由哪種機制偵測到，以及其餘的 fault 位於設計的哪個部分。fault list 有兩種，各有自己的 flow：

- **RTL**：設計中每個 signal 的每個 bit，分別 stuck at 0 與 stuck at 1（SA0、SA1）。速度快，也貼近原始碼。
- **Gate**：Yosys 由設計合成出的 netlist 中，每個 cell 的每個接腳。更貼近硬體，並提供每個區塊的涵蓋率，還能進一步產生 workbook，輔助依 ISO 26262-5 進行失效模式分析（FMEDA）。

全部使用開源工具：以 [Verilator](https://verilator.org) 模擬，以 [Yosys](https://github.com/YosysHQ/yosys) 合成。

設計可以是任何可合成的 SystemVerilog，自我測試可以是 testbench 能執行的任何東西：處理器核心上的程式，或由 testbench 施加的圖樣。faultgrade 對專案的要求是：

- 一個有三個 port 的 testbench，透過幾個函式回報（[doc/zh-TW/testbench.md](doc/zh-TW/testbench.md)）；
- 一個設定檔（[doc/zh-TW/config.md](doc/zh-TW/config.md)）。

[ibex-stl](https://github.com/JingJerYen/ibex-stl) 是給 Ibex RISC-V 核心使用的 software test library，就是用它量測的。

## 需要的工具

- [Verilator](https://verilator.org) 5.052 以上，以及它使用的 C++ 編譯器
- Python 3.11 以上，並安裝 [pyslang](https://pypi.org/project/pyslang/)
- 若要分析沒有影響的 fault，或使用 gate-level flow：具備 [slang frontend](https://github.com/povik/yosys-slang) 的 Yosys，以及 SAT solver `yices-sat`。這些都包含在 [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) 中。
- 只有 FMEDA workbook 需要：Python 套件 [openpyxl](https://pypi.org/project/openpyxl/)

若工具不在 `PATH` 中，可用環境變數 `VERILATOR`、`YOSYS` 與 `SAT_SOLVER` 指定。也會在 Yosys 旁邊尋找 solver。[docker/Dockerfile](docker/Dockerfile) 已裝好所有工具。

```sh
git clone https://github.com/JingJerYen/faultgrade.git
cd faultgrade
pip install .                   # 或：uv tool install .
faultgrade tools                # 找到了哪些工具，是否可用
```

兩種安裝方式都會提供 `faultgrade` 指令，本頁其餘部分都使用它；把 `.` 換成 `'.[fmeda]'` 會一併安裝 openpyxl。也可以不安裝，直接從 checkout 執行：把 checkout 的目錄加入 `PYTHONPATH`，再執行 `python3 -m faultgrade`。專案也可以像 ibex-stl 一樣，把它當作 git submodule。

## 範例

[example/](example/) 是一個小型計算器，有四個暫存器與一個序列乘法器，並附有由 testbench 執行、分成三段的自我測試。其中沒有處理器。兩種 flow 都只需幾秒：

```sh
make -C example rtl                   # 880 faults
make -C example gate YOSYS=<path>     # 6,478 faults
```

## 用在自己的專案

只需要 `faultgrade.toml` 與一個 testbench，`faultgrade init` 會為設計產生這兩者：

```sh
faultgrade init --top <module of the design> <its files>   # 或 -f <file list>
faultgrade rtl
```

它產生的 testbench 會把每個輸入都驅動為 0，把每個輸出與無 fault 的執行比對，並在 reset 後 100 cycles 回報通過：整個 flow 馬上就能執行，涵蓋率約為 0。接著要做的，就是用自我測試取代那個部分；testbench 需要什麼，見 [doc/zh-TW/testbench.md](doc/zh-TW/testbench.md)，[example/tb/tb.sv](example/tb/tb.sv) 是完整的範例。

`init` 依名稱尋找 clock 與 reset（找不到時用 `--clock`、`--reset` 指定；設計沒有 reset 時用 `--reset none`），並把 top 下一層中含有不只一個 instance 的每個 instance 設為一個 unit。若設計有 interface 或 inout port，需要在外面包一層只有一般 port 的模組。

## 步驟

![兩種 flow 的步驟](doc/img/overview.svg)

在專案 `faultgrade.toml` 所在的目錄中：

```sh
faultgrade rtl <program>              # RTL flow 的所有步驟，以及涵蓋率
faultgrade gate <program>             # gate-level flow 的所有步驟，以及 FMEDA workbook
faultgrade rtl report <program>       # 完整報告；gate-level 的用 gate report
```

若把程式列在設定檔 `[campaign]` 的 `programs` 中，單獨執行 `faultgrade rtl` 就會處理全部的程式，每個程式一個 campaign；`faultgrade rtl report` 也一樣，`gate` 亦同。若 testbench 本身就包含測試，則不需要程式：單獨執行 `faultgrade rtl` 會在沒有程式的情況下執行名為 `selftest` 的 campaign。

`faultgrade status` 顯示每個 flow 進行到哪裡、哪些結果已過期，以及接下來該執行的指令。

`rtl` 與 `gate` 只執行結果已過期的步驟：修改後再次執行，只會做該修改所需要的部分。執行可以中斷，再下同一個指令就會繼續。build 目錄中的 `faultgrade.log` 保存了畫面上的內容，以及每個步驟另外印出的訊息。campaign 以程式的檔名命名，例如 `build/selftest.hex` 的名稱是 `selftest`；`--name` 可以指定別的名稱，之後 `report` 也要使用該名稱。

每個步驟也都有自己的指令：

```sh
faultgrade rtl faults                 # 列出 signal，並切成 group
faultgrade rtl waive                  # 找出沒有影響的 fault（選用，需要 Yosys）
faultgrade rtl build                  # 編譯模擬器：一個無 fault，每個 group 一個
faultgrade rtl campaign <program>     # 注入每個 fault
faultgrade rtl report <program>       # 各 unit 的涵蓋率
```

在 netlist 上則是

```sh
faultgrade rtl build --golden         # RTL 模擬器，用來與 netlist 比對
faultgrade gate netlist               # 合成設計
faultgrade gate faults                # 列出接腳，並切成 group
faultgrade gate build
faultgrade gate campaign <program>
faultgrade gate report <program>
faultgrade gate fmeda <program>
```

單獨執行某個步驟時，若它所依賴的步驟已過期，會提出說明。使用 `campaign` 的 `--group` 與 `--limit`，可以只快速看一部分 fault。

## 文件

- [doc/zh-TW/testbench.md](doc/zh-TW/testbench.md)：testbench 必須具備什麼、回報什麼，以及模擬器會印出什麼
- [doc/zh-TW/config.md](doc/zh-TW/config.md)：設定檔的所有欄位
- [doc/zh-TW/flow.md](doc/zh-TW/flow.md)：fault list、模擬器、campaign、沒有影響的 fault
- [doc/zh-TW/gate.md](doc/zh-TW/gate.md)：gate-level flow：netlist、以接腳作為 fault 位置、各 instance 的涵蓋率
- [doc/zh-TW/fault-list.md](doc/zh-TW/fault-list.md)：指定要計入的 fault 清單，兩種 flow 都適用
- [doc/zh-TW/report.md](doc/zh-TW/report.md)：如何閱讀報告，以及查看單一 fault
- [doc/zh-TW/fmeda.md](doc/zh-TW/fmeda.md)：FMEDA workbook：它計算什麼，以及其中的數字能說明什麼
- [doc/zh-TW/forceable.md](doc/zh-TW/forceable.md)：Verilator 如何 force 一個 signal，以及為什麼 fault 只會影響讀取該 signal 的地方

## 測試

```sh
pip install pytest
python3 -m pytest                 # 全部，約半分鐘
python3 -m pytest -m "not sim"    # 不使用 Verilator，幾秒鐘
```

標記為 `sim` 的測試會在範例上執行 RTL flow，不使用 Yosys，並把報告與每個 fault 的結果和 [tests/expected](tests/expected) 比對。標記為 `gate` 的測試還需要 Yosys：包括分析沒有影響的 fault、gate-level flow 與 FMEDA workbook。它們的數字取決於 Yosys 的版本；tests/expected 中的數字來自 [docker/Dockerfile](docker/Dockerfile) 所用的 OSS CAD Suite。若修改本來就會改變這些數字，用 `FG_UPDATE_EXPECTED=1 python3 -m pytest tests/test_flow.py` 重新產生，並把差異放進同一個 commit。GitHub 會在每次 push 時執行這些測試，見 [.github/workflows/tests.yml](.github/workflows/tests.yml)。

## 授權

Apache License 2.0，見 [LICENSE](LICENSE)。
