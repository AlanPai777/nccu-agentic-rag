# evaluation/

標準答案（gold）與評測程式。**11 個題目**各有一個子資料夾（`gold.json`、建置它的 `build_gold.py`、來源原文與各系統的 run）。評測的設計、定義與決策見 `plan/phase_k_evaluation_design.md`（第 13 節是階段 3 的定義）。

## 目前結果：三個系統、三輪（2026-11-29～30）

同樣的 11 題、同一份 gold、同一套指標（`2026-11-29.all-keypoints`，計分 302 條），三輪的系統程式相同。11 題各題比例的平均，再取三輪平均：

| 指標 | B1 `bm25_only` | B2 `agent_tools` | B3 `full`（本系統） |
|---|---|---|---|
| Sentence Recall | 0.378 | 0.554 | 0.877 |
| Completeness | 0.330 | 0.501 | 0.757 |
| Hallucination（越低越好） | 0.011 | 0.007 | 0.008 |
| Evidence Support | 0.818 | 0.897 | 0.951 |

限制：只有三輪、沒有統計檢定；keypoint 由 Claude 判斷、不是盲測；部分 gold 是看過結果後修改的。

- 完整報告：`reports/three_rounds/report.md`（草稿，尚未提交時只在本機）；表格由同資料夾的 `report_tables.py` 從分數檔產生。
- 分數檔：第一輪 `batches/batch08/rescored_library_gold/`、第二輪 `batches/batch09/rescored_library_gold/`、第三輪 `batches/batch10/`。batch08、batch09 的原資料夾是用舊版 gold 算的，不要拿來和第三輪比。
- 各批細節：`batches/batchNN/findings.md` 與 `judging_notes.md`。

## 原則

1. **抽取，不是生成**：每個事實必須附出處原文的**逐字引句**。各題的 `build_gold.py` 寫檔前逐條驗證，找不到就中止。
2. **資料來源與日期寫明**：來源是 `output/` 快照與查證過的官網頁面（`sources/live/`）；聯絡人以現場資料為準。每份 gold 的 `data_as_of` 記錄日期。
3. **不指定單一人選**：問聯絡人時，該單位登記表裡任一位（或代表線）都算；答案列出的承辦人另由配對 keypoint 檢查姓名與分機。
4. **標準答案不依賴系統輸出**：事實從表單與頁面原文抽出，不是從系統答案反推。
5. **改 gold 一律改 `build_gold.py` 再重建**，不直接改 `gold.json`（`tests/test_builders_match_gold.py` 會檢查兩者一致）。

## run 的管理

- 每次 `run_system.py` 都建新資料夾 `runs/<run_id>/`，**不覆蓋舊的**；目前 `run_id` 是流水號 `run01`、`run02`…（`new_run_id()` 一個函式，之後要改隨機碼只改它）。
- 路徑不帶資訊。時間、模型、`system_version`、標籤都在 `prediction.json` 裡；看有哪幾次用 `python evaluation/list_runs.py evaluation/<題>`。
- **對照系統（計畫 13.22）的 run 放在同一題資料夾的另一個子資料夾**：B1 `bm25_only` → `runs_bm25_only/`、B2 `agent_tools` → `runs_agent_tools/`，`runs/` 一直是現有系統 B3（`full`）。各自的編號都從 `run01` 起算；`prediction.json` 的 `system` 欄位寫系統（B3 的舊檔沒有這個欄位，視為 `full`）。每個 run 的 live 快取放在該 run 的 `live_cache/`，開始時是空的（對照系統一直如此；`full` 2026-11-29 起也是，之前的 B3 run 用共用的 `rag/live/_cache/`）（`.gitignore` 已排除，不進 git）。看對照組用 `python evaluation/list_runs.py evaluation/<題> --system bm25_only`。
- 不要的 run 自己刪資料夾（像 Langfuse 自己決定刪不刪 trace）。已 commit 的，git 歷史還在；沒 commit 就刪掉就沒了。
- 刪掉最後一個之後，下一個 run 會重用那個編號，所以不要在文件或 commit 訊息裡永久引用某個編號；要引用就靠標籤。
- `cashier_contact/runs/` 裡 `run01` 是原 `20261109-234225`（改名時一併改了檔案裡的 `run_id`）；另外三個以時間命名的是更早的試跑，尚未整理。

---

# 評測管線與測試（2026-11-11）

下面的指令都在專案根目錄執行。指令以出納組為例，其他題目同樣用法。

## 管線

| 階段 | 指令 | 做什麼 | 需要核准 |
|---|---|---|---|
| 0 建 gold | `python evaluation/cashier_contact/build_gold.py` | 從來源原文建 `gold.json`，每條引句逐字驗證，找不到就中止、不寫檔 | 上網查證官網前要使用者批准 |
| 1 跑系統 | `python evaluation/run_system.py evaluation/cashier_contact/gold.json --label "…"` | 跑一次 `agentic_rag`，存 `runs/<run_id>/prediction.json`（答案與系統讀到的內容）；`--label` 選填；`--system bm25_only|agent_tools` 改跑對照系統（存 `runs_<system>/<run_id>/`，見下面「對照實驗」一節）；預設 `live=False`，`--live on` 才查現場（會連 nccu.edu.tw，`--browser off` 關瀏覽器），`--run-id` 指定資料夾名 | **會呼叫 ollama-cloud，要使用者指示才跑；`--live on` 另外要使用者批准連 nccu.edu.tw** |
| 2 程式計算 | `python evaluation/score_programmatic.py <gold> <run_dir>/prediction.json` | ROUGE-L、規則版 Accuracy、Context 的 Sentence Precision 與 Words P／R／F1（字串比對，只供比較；**Sentence Recall 不在這裡算**），並存下明細與輸入指紋 | 無，離線 |
| 3 準備 | `python evaluation/stage3.py prepare <gold> <run_dir>` | 產生 `trace_input.json`（答案正文＋答案模型實際看到的證據，**不含 gold**）與 `judge_input.json` | 無，離線 |
| 3 回推（隔離） | 只把 `trace_input.json` 複製到全新的空資料夾，交給新的子代理，寫出 `trace.json` | 答案拆成原子主張，為每個主張找證據；做法見 `cashier_contact/tests/README.md` | 開子代理要使用者同意 |
| 3 Keypoint 判斷 | 讀 `judge_input.json` 與 `trace.json`，寫 `judge.json` | 每個 keypoint 判 relevant／irrelevant／wrong／not_applicable，並連到直接陳述它的主張；**沒答對的 keypoint（含 not_applicable）另判 `in_context`（系統有沒有讀到那個事實），true 要附原樣引文** | 由 Claude Code 做，不呼叫 ollama |
| 3 驗證 | `python evaluation/stage3.py check <run_dir>` | `answer_span` 與每段證據 `quote` 必須是原文的子字串；被包含的短主張不重複計入；`in_context=true` 的引文必須在系統讀到的文字裡 | 無，離線 |
| 3 算分 | `python evaluation/stage3.py score <gold> <run_dir>` | 合併成 `scores.json` | 無，離線 |

跑系統與任何 `nccu.edu.tw` 請求前，先看 `CLAUDE.md` 的 Live fetch 一節；跑測試與評測一律設 `LIVE_BROWSER=off`（腳本已經在 import 前設好）。


## 歷史紀錄：第一輪完整結果（2026-11-15，單一系統、單次，舊版 gold）

11 題都用真實 run（live 開、Chromium 開）評過一輪：Q1 是 `batch05`（`cashier_contact` 的 `run06`），Q2～Q11 是 `batch06`；Q7、Q8、Q9、Q11 在系統修好（F35 表單快取種類、F36 下載連結行、F37 改寫後再用原問題搜尋）之後重跑一次，用 `run02`。結果在 `evaluation/batches/batch06/`：

- `report.md`：跨題報告，開頭有**總表**（每題的 run、第幾次、Completeness／Hallucination／Irrelevance／Sentence R／有依據比例／規則 Accuracy／不計分），每題一段（重跑原因、現場讀取狀態、warnings、disagreements）。
- `dashboard_all.jsonl`：11 題給儀表板（Q1 用 `batch05` 的 run06，由 `cases_all.json` 補進來）；`dashboard.jsonl` 只有 Q2～Q11。
- `manifest.json`：每題用哪個 run、`attempts`（之前的每一次）、`reruns`（每次重跑的理由）、git 版本與 live 設定。
- 每題的完整分數：`evaluation/<題>/runs/<run>/scores.json`。

單次樣本，不代表穩定度；規則版 Accuracy 有已知的比對缺陷（分機黏上下一個條列編號 F34、樓層要和單位名稱同一行 F38）。2026-11-30 起規則版比對前會拿掉答案裡的數學符號寫法（`$31$`、`\le`，F40）；改之前試算三輪共 99 個 run 只有 batch10 Q2 本系統的 3 條判定改變，所以改版前後的結果等同同一版。

## 對照實驗：B1／B2／B3（計畫 13.22，2026-11-23）

用同樣的 11 題、同樣的 gold 與指標，比較三個系統，看現有系統（B3）的設計有沒有帶來差別：

| 系統 | 是什麼 | 程式 |
|---|---|---|
| B1 `bm25_only` | 原問題查一次 BM25，整頁讀前 5 頁，一次 synthesis；沒有改寫、subdomain 提示、judge、工具、聯絡人節點、自我檢查 | `evaluation/baselines/bm25_only.py` |
| B2 `agent_tools` | agent 加五個工具；prompt 是 B3 的 `_AGENT_SYSTEM` 切掉「自動化機制說明」整段、什麼都不補；`search_texts` 回 BM25 前 5 頁列表（沒有 judge）、`get_page_tool` 不含辦公室偵測；沒有 plan、改寫、domain_router、resource／contact 節點與 self_eval；不設輪數上限 | `evaluation/baselines/agent_tools.py` |
| B3 `full` | 完整系統（`agentic_rag.py`）；batch07 引用 batch06 的 run，batch08 起和 B1、B2 同一批一起跑 | 不在這裡 |

三者共用同一個模型、`synthesis_node`、live 層（`apply_page`）、頁面索引與整條評測管線。`rag/` 不匯入 `evaluation/baselines/`。

```bash
# 預演（不送任何請求）
python evaluation/batch.py run --systems full,bm25_only,agent_tools      # 三個系統一起（batch08 起）
python evaluation/batch.py run --systems bm25_only,agent_tools --references batch06   # 只跑基準、引用舊的 B3（batch07 的做法）
# 真的跑（呼叫 ollama；live 開時連 nccu.edu.tw 並啟動 Chromium；要使用者這一輪明說）
python evaluation/batch.py run --systems bm25_only,agent_tools --references batch06 --live on --run [--only 1] [--resume batchNN]
python evaluation/batch.py rerun batchNN --only 7 --systems agent_tools --reason "…" [--run]   # 多個系統的批次，重跑一定要 --systems
python evaluation/batch.py export batchNN     # run 算分時的 gold 和現在不同會停下、不寫任何檔；--allow-gold-mismatch 放行
```

- manifest 的每筆有 `system`（`full` 不寫）；`cases_all.json` 的每筆有 `system` 與 `from_batch`；`dashboard_all.jsonl` 的列沒有 `system` 欄位就是 B3。儀表板有 Compare 檢視。
- 歷史紀錄，第一次對照（2026-11-23，`batch07`；目前結果見本檔開頭）：22 個 run 全部評測。**結果、值得看的現象與要如實說的限制在 `evaluation/batches/batch07/findings.md`，判斷時的取捨在同資料夾的 `judging_notes.md`**。11 題平均 Completeness：B1 0.363、B2 0.603、B3 0.776（當時的指標版本）；**用 `2026-11-29.all-keypoints` 重算是 0.354、0.549、0.776**（`batch07/rescored_all_keypoints/`）。單次樣本，B3 與 B1、B2 不是同時判的，不是盲的；B3 的 Q7、Q8、Q9、Q11 是修正系統後重跑的結果（只看其餘 7 題：0.205、0.499、0.817）。
- 測試：`test_live_cache_dir.py`、`test_baselines_bm25_only.py`、`test_baselines_agent_tools.py`、`test_systems_in_batch.py`（含 batch06 的 11 列重新匯出與現有檔逐位元組相同）。

## 指標版本：分母改為全部 keypoint（2026-11-29，`metrics_version` = `2026-11-29.all-keypoints`）

**為什麼改。** 以前條件不成立的條件式 keypoint 不進分母，同一題三個系統的分母不同（例如 Q5：60、46、44），少寫的答案分母較小。改成同一把尺（議題 F8）。

| 項目 | 現在 |
|---|---|
| 分母 K | 全部 keypoint，只扣 `excluded`；`not_applicable` 標籤保留，分數上算沒提到，**也要判 `in_context`** |
| 規則版 Accuracy | 命中 ÷ 全部 hard keypoint |
| Keypoint F1 | 2×Relevant ÷ (Relevant＋Wrong＋K)；沒講到任何事實時 Precision 沒有數值、F1 是 0 |
| Sentence Precision | 按字的位置算，重疊的原文只算一次 |
| Words、ROUGE-L | 標點與空詞不算詞 |
| 明細 | `scores.stage2.json` 的 `detail`（比中位置、詞表、ROUGE 對到的詞）與 `inputs`（gold 指紋、套件版本） |

**舊批次**：`python evaluation/rescore_batch.py evaluation/batches/<批次> --name <新資料夾>` 在複本上重算（併入 `<批次>/in_context_supplement.json` 的補判），原檔不改。版本之間不能直接比較。下面各節描述的是更早的版本。

**儀表板**：新版分數的列帶明細，展開某一題最下方的「Metrics」可看每個指標的分子、分母、項目與誰判的；Compare 有同一指標三系統並排、「各類 keypoint」與「漏在哪一段」兩張表。舊版分數檔照樣能載入，只是沒有這些。

## 指標版本：gold 可以標 `excluded`，先不計分（2026-11-15，`metrics_version` = `2026-11-15.excluded-keypoints`，議題 F39）

**改了什麼。** gold 的 keypoint 可以加 `"excluded": {"reason": …, "since": …, "issue": …}`，表示這個 keypoint 的定義不夠明確、先不計分。標了的 keypoint：

- **不進任何分母**：Completeness、Hallucination、Irrelevance、事實／答案為單位的 R、Context Sentence Recall、規則版 Accuracy、Words／Sentence 字串比對。
- **判定照舊保留**（`judge.json` 不改、仍要判斷與 `in_context`）；`scores.json` 的 `excluded_keypoints` 列出每一項的理由、議題編號與當時的判定，`keypoint.excluded` 是個數，漏斗裡那一列的 `verdict` 是 `excluded`；儀表板與批次報告都顯示「不計分」與理由。
- 它不是 `not_applicable`（那只給有 `applies_if` 的條件式 keypoint）。排除是**暫時的**：之後 gold 改寫清楚、或確認了意思，再拿掉旗標。

**目前只有一處**：`master_transfer`（Q7）的 K10、K11（上學期 12 月、下學期 6 月）。官方把 12 月的窗口標成「第 1 學期」、6 月標成「第 2 學期」（以申請所在的學期命名），轉所於次學期生效；答案常寫「12 月申請下學期」（生效學期的說法），現實中很可能相符，但 gold 沒說明，所以先排除。

**沒有標 excluded 的題目，數字與前一版逐位元相同**（只有版本號與兩個新的空欄位不同；`tests/test_excluded_keypoints.py` 與離線重算都驗證過）。有標的題目（目前只有 Q7）與前一版不能直接比較：Q7 `run02` 用新版算（Completeness 0.63、Hallucination 0），`run01` 保留舊版（K10、K11 照常計分）。

## 指標版本：Context 的「有沒有讀到」改由 Claude 判斷（2026-11-15，`metrics_version` = `2026-11-15.context-recall-judged`）

**改了什麼。** 以前 Context Sentence Recall（以及漏斗的 `in_context`）是拿 gold 抄下的原文句子，去系統讀到的文字裡逐字比對；網站改版（寫法、版面不同）就比不到，會誤報「沒讀到」。現在：

- 答對**而且有依據**的 keypoint，直接算「讀到」（答案那句話已經有「系統看到的內容」當依據）。條件不適用的不判。
- 其餘（沒寫、寫錯、答對但沒依據）由 Claude 判斷「事實有沒有在系統讀到的文字裡」，寫進 `judge.json` 的 `in_context`；判 true 要附一段**原樣抄自系統讀到的文字**的引文（`context_quote`），`stage3.py check`／`score` 驗證它真的在那裡，驗證失敗算沒讀到；沒判斷也算沒讀到並警告。
- **Context Sentence Recall = 讀到的 keypoint ÷ 適用的 keypoint**（分母含引用登記表的 keypoint，以前它們被排除）。
- **Sentence Precision 與 Words P／R／F1 仍是字串比對的機械指標，只供跨 run 比較**（Precision 的分母是整頁，永遠很小）。**Sentence F1 混合兩者**（R 來自 Claude 判斷，P 來自字串比對）。
- 階段 2 不再算 Sentence Recall／F1，也不再有「聯絡人漏斗」；`scores.stage2.json` 裡 `context.string_match` 是字串比對的逐項結果，只用於 Precision，不代表有沒有讀到。

**沒有改的。** Completeness、Hallucination、Irrelevance、事實／答案為單位的 P／R／F1、有依據的主張比例、規則版 Accuracy、ROUGE-L 都照舊；測試鎖住「`in_context` 怎麼判都不影響這些數字」（`tests/test_stage3_in_context.py`）。

**不能直接比較。** 此版本之前算的 Context Sentence Recall／F1（含 `cashier_contact` 的 `run01`、`run02`）是舊定義；`scores.json` 與 `dashboard.jsonl` 都帶 `metrics_version`，儀表板頁面會顯示版本，混了版本的檔案會標出來。例：Q1 的 `run03` 舊定義 Sentence R = 0.33（3 個 keypoint 只有 1 個的 gold 句子逐字找得到），新定義 = 0.67（K2、K3 答對有依據直接算讀到，K1 由 Claude 看過系統讀到的文字，沒有總機，判沒讀到）。

**Gold 的引用。** 引用只是「這個事實的出處」（`gold_check` 仍驗證它們逐字在來源裡），不再拿來和系統的文字比對；gold 的事實以新網站（現場頁面）為準，各題 `build_gold.py` 透過 `evaluation/live_refs.py` 為「只有快照引用」的 keypoint 補上同一句話的現場引用（只新增）。表單內容現場要登入看不到，只能用快照。

## 測試

```bash
python -m unittest discover -s evaluation/tests -v     # 離線，不呼叫任何 LLM（約 5 分鐘）
python evaluation/compare_tests.py evaluation/cashier_contact/tests/tampered_v1    # 隔離回推記錄與鑰匙的比對
```

| 測試檔 | 檢查什麼 |
|---|---|
| `test_metric_rules.py` | 2026-11-29 的指標規則：重疊原文只算一次、標點不算詞、沒講到事實時 F1 是 0、存下的明細重算得出分數 |
| `test_rescore_batch.py` | 批次重算：原檔不改、補判併進複本、對不上就停、不覆寫 |
| `test_export_detail.py` | 匯出列的明細重算得出分數；舊版分數匯出不帶明細 |
| `test_split_answer.py` | 答案剝除：資料狀態、來源行、「——選擇原因：…」；正文裡的「來源」二字、非網址的來源行不會被誤剝 |
| `test_rule_accuracy.py` | 規則版 Accuracy 在 7 種手寫答案上的判定：K1 總機、K2 任一允許分機、K3 條件式（配對）；未知分機、禁止值、不適用 |
| `test_stage3_prepare.py` | 證據的篩選與剝除（contact_page、節點指示、標記行、純網址的來源行）；`prepare` 的輸入不含 gold |
| `test_stage3_check.py` | 主張驗證：片段與引文要是原文、編造引文降級、重疊與包含、同一段文字出現兩次不算重疊 |
| `test_stage3_score.py` | **定義凍結檢查**：乾淨、改壞、沒列承辦人三個案例的所有分數；不一致與缺漏的判斷 |
| `test_compare_tests.py` | 比對腳本：記錄的 run1 抓到 6/6、對照 3/3；漏抓、誤判對照、ambiguous、未涵蓋、結束碼 |
| `test_builders_match_gold.py` | 每支 `build_gold.py` 不寫檔執行的產出要和提交的 `gold.json` 相同 |
| `test_build_gold_safe_write.py` | 第 6 題建置檢查失敗時，原本的 `gold.json` 不動 |
| `test_export_gold_check.py` | 匯出前比對算分時的 gold 指紋 |
| `test_gold_files.py` | 通用：掃 `evaluation/*/gold.json`，引文都在來源原文、編號不重複、允許集合一致 |
| `test_live_cache_dir.py` | `LIVE_CACHE_DIR`：設定時整個 live 快取（sqlite 與 pdf 資料夾）一起搬走，不設或空白維持原路徑；子程序測試，不碰真實快取 |
| `test_baselines_bm25_only.py` | B1：查詢用原問題、不給 subdomain、去重取前 5 頁、頁面標頭與 `get_page_tool` 逐字相同、失敗頁的訊息、一次 synthesis；離線（索引、頁面讀取、synthesis 都是替身） |
| `test_baselines_agent_tools.py` | B2：prompt 衍生（切掉自動化機制段落、什麼都不補、標題變了就報錯）、工具清單、`search_texts` 格式、`get_page` 包裝與 B3 輸出一致且不做辦公室偵測、圖的結束條件（連續 3 次相同呼叫）、錯誤向外傳；離線（agent 是腳本） |
| `test_systems_in_batch.py` | 對照系統在 `run_system.py`／`batch.py`／匯出：`runs_<system>` 資料夾與 live 快取位置、manifest 的 `system` 與 `references`、重跑要 `--systems`、失敗樁、匯出重組 `cases_all.json`、批次 06 的列重新匯出與現有檔逐位元組相同

`test_stage3_score.py` 的數字是與使用者確認過的指標定義。這個測試失敗，代表有人改了指標的算法：那是定義變更，要註明版本，舊分數不能與新分數直接比較。

固定資料在 `evaluation/tests/fixtures/`（出納組乾淨 run 的 prediction、隔離回推、判斷，以及改壞答案的判斷）；改壞答案本身與隔離回推記錄在 `cashier_contact/tests/tampered_v1/`，測試直接讀它，不複製。

## 檔案

| 檔案 | 用途 |
|---|---|
| `run_system.py` | 階段 1：跑系統並存 prediction；`split_answer` 也在這裡 |
| `batch.py` | 真實批次（設計稿 13.18）：`plan`／`run`／`rerun`／`status`／`export`。`run` 與 `rerun` 沒有 `--run` 一律預演；`rerun batchNN --only 7,8 --reason "…"` 把這批裡某幾題再跑一次（新的 run、舊的保留，沿用這批的 live 設定，manifest 記 `attempts`／`reruns`，更新 `cases_all.json`，離線計分與 prepare；回推與判斷另外做）；每題一個子程序、單題逾時預設 600 秒（連 Chromium 一起殺）、402 整批停下、`--resume` 接續（逾時與出錯的題目不重跑，除非 `--retry-failed`）；跑完離線計分並出 `summary.md`，`export` 產生 `dashboard.jsonl` 與 `report.md`（報告有每題一列的總表與「第幾次」；有 `cases_all.json` 時也重產 `dashboard_all.jsonl`）；輸出在 `evaluation/batches/batchNN/`。不呼叫 Claude、不開子代理。題目與順序在 `batch_questions.json` |
| `score_programmatic.py` | 階段 2 |
| `stage3.py` | 階段 3：`prepare`、`check`、`score`；`OUTPUT_FORMAT` 是給判斷者的格式與規則 |
| `compare_tests.py` | 隔離回推結果與鑰匙的比對 |
| `list_runs.py` | 列出一題所有 run 的標籤、時間、模型、版本、分數（唯讀、離線） |
| `leave_form_download/` | 休學申請表下載題（第一題資源類）：`gold.json`（K1 表單編號、K2 moltke 網址）、`build_gold.py`、`sources/`（含 moltke 連結回 302 的查證記錄）、`tests/pipeline_setup/`（4 份假設答案的流程測試，`report.md`，不是評測結果） |
| `course_limit/` | 選課上限題：`gold.json`、`build_gold.py`、`sources/`（快照複本、現場 PDF／HTML 與 `live_check.md` 查證記錄）。第一題非聯絡人題，7 個 keypoint（一個事實一個；數字型 `hard`、文字敘述型 `semantic`）；`tests/pipeline_setup/` 是用假設答案讓管線跑一次的流程測試（`report.md`，不是評測結果） |
| `registry/` | 單位登記表（各題共用、只維護一份）：`registry.json`（註冊組、生僑組、國合處的人員、樓層、代表線，以及表單；每個名字同時記快照與現場兩種寫法，每條都附逐字引句與來源）、`build_registry.py`（建置並逐字驗證）、`registry_lib.py`（比對：姓名＋分機、樓層、表單連結；gold 用 `"registry": {...}` 欄位引用）、`f19_gap_report.py`（F19 差距報告：新舊頁面的狀態、系統原本的解析器能讀出幾個人；只讀、離線）、`fetch_live_page.py`（人員頁一律用動態抓取，預設只列網址，加 `--run` 才送）、`sources/`（快照複本與現場原始頁面、`live_check.md` 查證記錄） |
| `resumption/` | 如何辦理復學（第一題跨處室程序題）：`gold.json`（27 個 keypoint，蓋章一個單位一個 keypoint；11 個引用登記表）、`build_gold.py`、`sources/`、`tests/pipeline_setup/`（5 份假設答案的流程測試，`report.md`，不是評測結果） |
| `leave_of_absence/` | 如何辦理休學（第二題跨處室程序題）：`gold.json`（66 個 keypoint，20 個引用登記表，14 個選擇性）、`build_gold.py`、`sources/`（含總務處 8 頁新人員頁）、`tests/pipeline_setup/`（5 份假設答案的流程測試，`report.md`，不是評測結果）。舊的 `old_leave_of_absence/` 只當參考，不是評測的一部分 |
| `leave_and_library_phone/` | 如何辦理休學，圖書館的電話是多少（複合題）：`gold.json`（68 個 keypoint；A 部分 K1–K60、K68–K73 整份匯入第 5 題，B 部分 K74、K75 圖書館電話：任一支一般電話算回答、列出的要全部正確，引用登記表；2026-11-30 起，之前是一條電話一個 keypoint）、`build_gold.py`（建置時複製第 5 題的 gold 與 sources）、`part_scores.py`（A、B 兩部分各自的 Completeness）、`tests/pipeline_setup/`（5 份假設答案的流程測試，`report.md`，不是評測結果） |
| `master_transfer/` | 碩士班轉系所需要經過哪些單位同意（並行雙處室）：`gold.json`（30 個 keypoint，其中 2 個不計分；原系所與轉入系所兩邊同意、教務處三道簽章、規定與日期，日期用 semantic，表單連結與註冊組聯絡人引用登記表）、`build_gold.py`、`sources/`（含現場 curl 與 `live_check.md`）、`tests/pipeline_setup/`（5 份假設答案的流程測試，`report.md`，不是評測結果） |
| `dorm_deposit/` | 搬離宿舍如何辦理退還住宿保證金（鏈式依賴）：`gold.json`（25 個 keypoint；填表 → 宿舍服務台檢查寢室簽章 → 三天內到住宿組 → 匯款，順序用專門的 keypoint 考；表單連結與住宿組、出納組聯絡人引用登記表）、`build_gold.py`、`sources/`（含現場 curl 與 `live_check.md`）、`tests/pipeline_setup/`（5 份假設答案的流程測試，`report.md`，不是評測結果） |
| `master_double_major/` | 碩士班雙主修輔系申請需要經過哪些單位審核（三段連續審核）：`gold.json`（24 個 keypoint；所屬學系所 → 申請學系所 → 教務處註冊組，順序與各站簽核人用專門的 keypoint 考；表單連結與註冊組聯絡人引用登記表）、`build_gold.py`、`sources/`（含現場 curl、辦法 PDF 與 `live_check.md`）、`tests/pipeline_setup/`（5 份假設答案的流程測試，`report.md`，不是評測結果） |
| `overseas_exchange_credit/` | 出國交換學分抵免，體育、通識、外文通識分別送哪個單位（條件分岔）：`gold.json`（30 個 keypoint；體育→體育室、一般通識→通識教育中心、外文通識→外文中心三個必要，順序用 K15；表單連結、註冊組與三個審查單位的聯絡人與樓層引用登記表）、`build_gold.py`、`sources/`（含現場 curl、動態抓取的人員頁、辦法 PDF 與 `live_check.md`）、`tests/pipeline_setup/`（5 份假設答案的流程測試，`report.md`，不是評測結果） |
| `cross_school_double_major/` | 政大學生跨校修讀台聯大雙主修需要經過哪些單位審核（跨校的四站連續審核）：`gold.json`（22 個 keypoint；原就讀學校主修學系 → 原校註冊組 → 加修學校加修學系 → 加修學校註冊組，順序與各站簽核人用專門的 keypoint 考；表單連結與政大註冊組聯絡人、樓層引用登記表）、`build_gold.py`、`sources/`（含現場 curl、辦法 PDF 與 `live_check.md`）、`tests/pipeline_setup/`（5 份假設答案的流程測試，`report.md`，不是評測結果） |
| `dashboard/` | 逐題分數頁面的原型（階段 5）：`index.html`（本機完整檔，開啟後用 Choose File 載入 `.jsonl`；指標分兩層、右側滑出的指標說明、11 題兩個分組；展開區的 Ground Truth 是像 Prediction 的真實參考答案（gold 的 `reference_answer`，只顯示不評分，標記格式見 `evaluation/reference_answer.py`），可替換處標「可替換」（登記表人員或分機，姓名須對上分機），少數 hard 事實標「不可替換」）、`export_scores.py`（把各題的評測結果組成每題一行的 `.jsonl`；`--root` 指到重算批次的資料夾）、`row_detail.py`（每個指標的明細）、`build_preview.py`（產生內嵌預覽資料的 `sample/preview.html`；給兩個參數 `<資料.jsonl> <輸出.html>` 可產生別的預覽，例如比較分頁的示意版 `sample/preview_compare.*`，其中 B1、B2 的數字是編的）；資料列可有選填的 `system`（缺值＝`full`），有多個系統時頁面出現系統切換與 Compare 分頁，表格上方的「n questions × k runs each」由資料算出（設計見計畫 13.22）、`sample/`（預覽用的案例清單與 `.jsonl`；預覽資料有假設答案，不是評測結果） |
| `baselines/` | 對照系統（計畫 13.22；B3 是現有系統，不在這裡）：`base.py`（基底類別：各自取資料，再用同一個 `synthesis_node` 寫答案，回傳與 `agentic_rag.run()` 同形的結果；共用的頁面讀取與 ToolMessage 格式）、`bm25_only.py`（B1：原問題查 BM25 取前 5 整頁、一次 synthesis，沒有改寫、subdomain 提示、judge、工具、連結、表單、聯絡人與自我檢查）。只從 `rag/` 匯入，`rag/` 不匯入它們；`agent_tools.py`（B2：agent + 工具迴圈；prompt 是 B3 的 `_AGENT_SYSTEM` 切掉「自動化機制說明」整段、什麼都不補（`derive_prompt`，B3 的 prompt 改了切不到時會報錯）；`search_texts` 回 BM25 前 5 頁列表、沒有 judge；`get_page_tool` 是不含辦公室偵測的包裝；其餘三個工具直接用 B3 的；沒有 plan、改寫、domain_router、resource／contact 節點與 self_eval；不設輪數上限，只有連續 3 次相同呼叫就結束的規則）。`__init__.py` 只放系統名稱與各系統的 run 資料夾名（`runs_name`）。用法：`run_system.py gold.json --system bm25_only|agent_tools`（結果放 `<題>/runs_<system>/runNN/`，live 快取放在那個 run 的 `live_cache/`，git 不收；預設 `full` 仍是 `runs/`）；`batch.py run --systems bm25_only,agent_tools --references batch06` 每題各跑一次，B3 不重跑，匯出時引用 batch06 的 run；`batch.py rerun` 有多個系統時要加 `--systems`；dashboard 的列沒有 `system` 欄位 = full |
| `reports/three_rounds/` | 三輪評測報告 `report.md` 與產表腳本 `report_tables.py`（不加參數 = 核對表格；`--write` 重填） |
| `contact_keypoints.py` | 各題 `build_gold.py` 共用的聯絡人配對 keypoint |
| `Old_leave_of_absence/` | 舊的事實表格式材料（見文末歷史紀錄），不是評測的一部分 |
| `rescore_batch.py` | 指標改版後把一個批次另算一份（離線，見上面的指標版本一節） |
| `cashier_contact/` | 出納組：`gold.json`、`build_gold.py`、`sources/`（來源原文複本與官網查證記錄）、`runs/`（每次 run）、`tests/`（隔離回推材料） |
| `tests/` | 評測程式的單元測試與 fixtures |

---

# 歷史紀錄：事實表格式（`Old_leave_of_absence/`，已被 `gold.json` 取代）

## `Old_leave_of_absence/` 內容

| 檔案 | 用途 |
|---|---|
| `reference_answer.md` | 給人讀的標準答案（短版）：重點（怎麼辦、去哪裡，聯絡人跟著各站走）＋補充＋附表，不含事實編號 |
| `facts.jsonl` | 事實表（56 項）：`id`、`layer`（1 流程、2 位置/電話）、`content`、`quote`（原文引句）、`source`、`source_url`、`acceptable_expressions`、`note` |
| `candidates.jsonl` | 各站聯絡人候選（41 筆）：`station`、`tier`（source_specified 來源指定／duty_derived 依職掌／head 單位主管／other_staff 同處室但職掌不符）、`scope`、`basis`（原文依據）、`person_source`。個人只是候選，唯一要求是「人屬於那一站」 |
| `contradictions.jsonl` | 易寫錯的數字與處室，含自然語言說明與**草稿**正規式 |
| `crosscheck.md` | 與舊 criteria 的逐項對照 |
| `sources/` | 引用到的來源原文複本（23 份：表單、aca／osa／oic 頁面、人員索引條目；osa FAQ 只複製引用段落），檔頭標註來源檔案與網址 |
| `sources/forms/` | 三張表單的**原始 PDF**（QP-T01-03-02 休學/保留學籍申請書、QP-T01-02-05 委託書、QP-T01-03-04 提早復學申請書），自 `output/aca/supplementary/` 複製，與原檔逐位元相同 |
| `runs/` | 真實系統答案與判讀（`run1_*`） |
| `build_facts.py` | 產生以上檔案的腳本（可重跑） |

## 當時的已知限制

- 聯絡人的「選擇原因」是模型寫的，不在來源裡，標準答案不收，評分時如何處理另行討論。
- `contradictions.jsonl` 的正規式是草稿：已用 6 句刻意寫錯的句子確認能命中，並確認不會誤判標準答案本身的句子；**尚未用真實系統答案測試**，不要直接當評分規則。
- `acceptable_expressions` 是人工列出的常見說法，覆蓋度要等跑過真實答案才知道。
- `facts.jsonl` 的事實由人逐條讀原文挑選，不是窮舉原文每一句；沒有被選入的句子不代表不重要。
- 重跑 `build_facts.py` 需在專案根目錄、`output/` 存在的情況下執行。
