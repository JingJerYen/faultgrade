# RTL flow

[English](../flow.md) | **繁體中文**

> 本文譯自英文版；內容不一致時，以英文版為準。

說明 campaign 的組成：fault list、模擬器、執行，以及去除沒有影響的 fault 的分析。專案需要提供什麼，見 [testbench.md](testbench.md)；如何閱讀結果，見 [report.md](report.md)。

| 步驟 | 指令 | 做什麼 | 寫入 build 目錄的內容 |
| --- | --- | --- | --- |
| fault list | `faultgrade rtl faults` | 列出 fault 位置，並切成 group | `faults/` |
| 分析 | `faultgrade rtl waive` | 找出沒有影響的 fault（選用） | `faults/waive.csv`、`analysis/` |
| 模擬器 | `faultgrade rtl build` | 一個無 fault，每個 group 一個 | `sim/` |
| campaign | `faultgrade rtl campaign` | 每個 fault 執行一次 | `campaign/<name>/results.db` |
| 報告 | `faultgrade rtl report` | 各種表格 | |

`faultgrade rtl <program>` 會依序執行所有步驟，每個步驟只在必要時執行，見[一次執行所有步驟](#一次執行所有步驟)。`faultgrade init` 會產生設定檔與一個起步用的 testbench，見 [README](../../README.zh-TW.md#用在自己的專案)。程式碼在 `faultgrade/`，每個步驟一個模組。

這是 RTL level 的 flow：fault 位置是 signal 的一個 bit。同樣的 campaign 在 gate netlist 上是另一個 flow，那裡的 fault 位置是 cell 的接腳，見 [gate.md](gate.md)。

這裡作為範例的數字來自 [ibex-stl](https://github.com/JingJerYen/ibex-stl)，也就是給 Ibex RISC-V 核心使用的 software test library，核心 config 為 `small`。

## Fault list

一個 fault 就是某個 RTL signal 的一個 bit，從 testbench 回報 `StatusInject` 起，到執行結束為止，固定在 0 或 1。

`faultgrade rtl faults` 用 pyslang 展開設計，列出 instance `scope` 之下的每個 net 與變數，unpacked array 的每個元素各自算作一個 signal。寬度為 w 的 signal 有 2w 個 fault。該設定沒有選到的 generate 分支不會產生任何 fault。

符合 `exclude` 的 signal 會被排除，每個 fault 則歸在第一個 prefix 與其路徑相符的 `[[faults.unit]]`，報告就以它所屬的 unit 呈現。自訂清單（`[faults]` 的 `list`）可以選擇要計入哪些 fault，見 [fault-list.md](fault-list.md)。

## 模擬器

只有在編譯模型時，以 `.vlt` 檔中的 `forceable` 告訴 Verilator，signal 才能被 force；而每個這樣的 signal 都會讓模型變慢：全部都可以 force 時，模型大約比完全不能 force 時慢一千倍。因此 signal 會切成 group，每個 group 有 `group_signals`（50）個變數，並各自編譯成一個模擬器。模組的變數不是在所有 instance 中都可以 force，就是都不行，因此這些 instance 會放在一起；陣列只算一個。

不能 force 的部分全都交給 Verilator 的最佳化處理，它可能會把這些部分與驅動它們的邏輯合併。force 仍然只會影響讀取該 signal 的地方：[forceable.md](forceable.md) 以一個小型設計說明原因。

`faultgrade rtl build` 會編譯所有模擬器，以及一個稱為 `golden` 的無 fault 模擬器。原始檔與選項都沒有改變的模擬器不會重新編譯。

## 執行 campaign

`faultgrade rtl campaign <program>` 會做三件事，然後為每次執行分類並存下結果。

![campaign 的流程](../img/campaign.svg)

1. **無 fault 的執行。** 程式在 `golden` 上執行，必須通過。它的長度決定有 fault 時的 cycle 上限，即 `hang_factor` 倍；它的輸出雜湊值則保留作為參考。它依序回報的測試，就是 monitor 對其他每次執行的預期；monitor 的時間窗，則是把 `monitor_window` 套用在它兩次回報之間的最短與最長時間上：從最短時間的一半，到最長時間的一倍半。
2. **檢查每個模擬器。** 每個 group 的模擬器會在沒有 fault 的情況下執行程式，行為必須與 `golden` 完全相同：結果相同、長度相同、每個 cycle 的輸出相同，並且 monitor 判定通過。不符合的模擬器不會使用：它的 fault 不會有結果，campaign 會失敗，報告則把這些 fault 算作未偵測到。
3. **每個 fault 執行一次**，使用它所屬 group 的模擬器。fault 透過 VPI force，並讀回以確認確實生效。

結果一出來就會寫入資料庫。中斷的 campaign 會從停下的地方繼續；`--fresh` 則重新開始。資料庫會記錄這些結果是用什麼得到的：程式、fault list，以及編譯模擬器所用檔案的摘要。若其中之一在那之後改變，campaign 會拒絕繼續加入結果，並要求使用 `--fresh`；在 `faultgrade rtl` 之中，則會改為捨棄舊結果。fault 在哪個 group 模擬並不會記錄：執行時才會查詢，因此可以重新切分清單而不遺失任何結果。`--group` 與 `--limit` 可以限制只執行某些 group，或每個 group 只執行一定數量的 fault，方便快速查看。

每次執行如何分類，見 [report.md](report.md#各種結果)。

## 一次執行所有步驟

`faultgrade rtl <program>` 會依序執行各步驟，並為每個步驟印出一行。build 目錄中的 `faultgrade.log` 也有同樣的內容，並記錄指令與下達時間，每個步驟那行之下還有它另外印出的訊息，例如各 unit 的 fault list。沒有指定程式時，會使用設定檔 `[campaign]` 中 `programs` 列出的程式，每個程式各有一個 campaign 與涵蓋率步驟。若設定檔也沒有列出，就在沒有程式的情況下執行 testbench，campaign 名稱為 `selftest`。

```
1. Fault list .......................... 880 faults, 4 groups; up to date
2. Waive analysis ...................... 32 faults without effect; up to date
3. Simulators .......................... 1 golden, 4 fault simulators; up to date
4. Campaign selftest ................... build/selftest.hex
   4.1 Golden run ...................... PASS in 219 cycles; hang limit 1438 cycles
   4.2 Fault-free check ................ 4 of 4 fault simulators identical to the golden run
   4.3 Fault runs ...................... 880 of 880 faults to run, 16 jobs
5. Coverage selftest ................... detected 835 of 880 faults (94.89 %); ...
```

步驟只有在結果已過期時才會重做。fault list 與分析會在 `stamps/` 保存其來源的摘要：原始檔、include 目錄中的檔案、巨集，以及它們用到的設定欄位。使用哪些工具不列入，因為那取決於環境：換用另一個版本的 Yosys 之後，請手動重新執行 `faultgrade rtl waive` 與 `faultgrade gate netlist`。模擬器只要沒有任何 Verilator 讀取過的檔案比它新，且命令列相同，就算是最新的。campaign 會繼續執行，除非如上所述，它的結果是用別的東西得到的。若原始檔改變，但重新產生的 fault list 內容相同，檔案就會維持原樣，不會因此重新編譯模擬器。

`faultgrade status` 會做相同的檢查，但不改變任何東西：顯示兩種 flow 的每個步驟是否為最新、每個 campaign 有多少 fault 已有結果以及是否仍然有效，並指出接下來該執行的指令。

沒有 Yosys 時會跳過分析，已過期的 waive 清單會刪除而不會使用。每個步驟仍可單獨執行；若它依賴的步驟已過期，它會說明，然後繼續執行。

## 沒有影響的 fault

許多 fault 不論用什麼測試都無法偵測，因為它們不會改變任何離開設計的東西：設定所關閉的功能的邏輯，或從不改變的 bit 被固定在它原本的值。把它們算作未偵測到，並不能說明自我測試的好壞。

`faultgrade rtl waive` 不需模擬就能找出這種 fault。它用 Yosys 把 `module` 指定的模組合成為 gate netlist，並為 fault 標上以下其中一個原因，或不標：

| 原因 | 意義 |
| --- | --- |
| `CONST0`、`CONST1` | 該 bit 始終是這個值，因此固定在這個值不會改變任何東西 |
| `UNOBSERVABLE` | 該 bit 所能改變的一切都不會到達該模組的輸出 |

- 若不論模組輸入為何，某個 bit 都是 0 或都是 1，它就是常數。對 flip-flop 而言，這是對 reset 值做歸納：先假設各 flip-flop 都維持 reset 值，再剔除可能得到別的值的那些。
- 若 fault 在某個 bit 上造成的差異能到達輸出，該 bit 就是可觀察的。分析會從 fault 開始，沿著差異往前追蹤。當 gate 的其他輸入已決定其輸出時，差異就無法通過，例如 select 為常數的多工器所不選的那個輸入。

`faultgrade/waive.py` 對兩者有完整說明。分析只會 waive 它能證明的 fault；有疑問時一律保留。

netlist 的行為必須與模擬器相同，有 fault 時也一樣。因此交給 Yosys 的原始檔副本會去掉 `unique` 與 `priority` 這兩個字。`unique case` 保證不會有兩個分支同時成立，Yosys 會利用這一點，把行為與 default 相同的分支省略。但 select signal stuck 時，兩個分支可能同時成立：模擬器會採用第一個，netlist 會採用另一個，於是有影響的 fault 會被判定為沒有影響。

waive 只會改變報告。已 waive 的 fault 仍會照常注入，用來檢查分析：每一個都必須通過，且設計的輸出在任何 cycle 都沒有不同。只要有任何其他情況，就會回報為錯誤。

### 永遠到不了的狀態

逐 bit 做的歸納看不出狀態機從不進入某些狀態。以 Ibex 為例，雖然 debug request 接到 0，它仍看不出核心從不進入 debug mode。因此會再用 SAT solver 做同樣的歸納（`faultgrade/prove.py`），同時考慮所有 bit：

1. **Flip-flop。** 每個 reset 值為常數的 flip-flop 都是候選，不需要人工列出。solver 取得設計的一個 cycle，其中候選者為 reset 值，其他 flip-flop 與所有輸入則為任意值，並判斷是否有候選者會得到別的值。會的就剔除，再問一次，直到答案是不會為止。剩下的就永遠維持 reset 值。
2. **Gate。** 固定這些 flip-flop 的值之後，逐一詢問 solver：是否存在其他 flip-flop 與輸入的某種組合，使該 gate 的輸出與它在隨機模擬中的輸出不同。

以 Ibex 為例，它找出 `debug_mode_q` 始終為 0，`dcsr`、`depc` 與兩個 `dscratch` 暫存器維持 reset 值，controller 從不進入 debug 狀態，並由此推出只在 debug mode 有意義的 net：debug 暫存器的寫入致能，以及進入 debug mode 的請求。它也會找出與 debug 無關的部分，例如設定中未啟用的功能的錯誤 flip-flop。`analysis/proved.txt` 列出每個 bit，`proof.log` 說明證明的過程。solver 是 `yices-sat`，隨 OSS CAD Suite 中的 Yosys 一起提供；`$SAT_SOLVER` 可以指定另一個能讀取 DIMACS 檔並印出 model 的 solver。

證明出的常數與其他常數的使用方式相同。安全性來自追蹤的方式：只有在差異尚未到達某個常數本身時，該常數才能阻擋差異：

- 若 fault 破壞了常數所依據的條件，差異就會到達該常數，之後它就不再阻擋任何東西。例如 `debug_mode_q` stuck at 1，或讓指令能寫入 `dcsr` 的 fault，都會保留。
- 常數被固定在相反值，和其他 fault 一樣處理。只有追蹤顯示沒有任何東西讀取該 bit 時，才會 waive。

它找不到的情況：

- **只找維持單一值的 bit。** 若事實涉及多個會改變的 bit，例如兩個狀態從不同時有效，就不會去找；因這種事實而為常數的 flip-flop 也找不到。
- **只看任意狀態之後的一個 cycle。** 其他 flip-flop 可以是任意值，因此 solver 也會以設計永遠到不了的狀態作為反例。只有從那種狀態才會離開其值的 flip-flop，也會被剔除。
- **改變了但沒有人使用的值。** `depc` 的某個 bit stuck 在與它原本不同的值，就會使 `depc` 不同。在 debug mode 之外沒有指令能讀取它，這是把兩個設計並排比較才看得出的性質，沿著連線追蹤是看不到的。這些 fault 會留在清單中，算作任何程式都偵測不到的 fault。
- **需要時間**：對 Ibex 約需一分半鐘，大部分花在逐一詢問 gate；在使用單週期乘法器的 config 中需要六到八分鐘。

沒有任何 fault 是人工排除的：每次執行時 waive 的內容，都是工具重新證明的結果。

有兩項限制需要知道：

- **分析是保守的**，因此未偵測到的 fault 中仍有一些其實沒有影響。特別是當 netlist 把某個 bit 直接接到常數時，若該 bit 被固定在相反值，分析無法判斷。
- **分析有一個盲點。** 若程序區塊呼叫的函式讀取了模組的變數，分析不會認為該區塊讀取了那個變數；見 `faultgrade/enumerate.py` 中的 `readback`。防範這種情況的方法，是照樣注入已 waive 的 fault。
