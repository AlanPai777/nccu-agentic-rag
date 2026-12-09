# batch09 重算（rescored_library_gold）

重算日期：2026-11-30

指標版本 `2026-11-29.all-keypoints`。同一批系統答案，用目前的 gold 與登記表，併入補判與改判後重算；`batch09` 原本的檔案沒有改。

- run：33 個
- 補判的 in_context：0 筆（`batch09/in_context_supplement.json`）
- 補判與改判的 keypoint：27 筆（`batch09/judge_supplement.json`）
- 這個資料夾裡的 gold.json、prediction.json、trace*.json、judge*.json 是複本（judge.json 併入補判，judge_input.json 是當時給判斷者的原樣）
- 重現：`python evaluation/rescore_batch.py evaluation/batches/batch09 --name <新的資料夾名>`
- 儀表板載入 `dashboard_all.jsonl`

## 各題平均：原版本 → 新版本

| 指標 | B1 bm25_only | B2 agent_tools | B3 full |
|---|---|---|---|
| Sentence R | 0.377 → 0.376 | 0.574 → 0.571 | 0.867 → 0.871 |
| Completeness | 0.332 → 0.332 | 0.533 → 0.530 | 0.737 → 0.740 |
| Hallucination | 0.010 → 0.010 | 0.011 → 0.011 | 0.003 → 0.004 |
| Evidence Support | 0.857 → 0.857 | 0.866 → 0.866 | 0.955 → 0.955 |
| Keypoint F1 | 0.427 → 0.428 | 0.655 → 0.650 | 0.836 → 0.838 |
| Accuracy | 0.340 → 0.342 | 0.461 → 0.448 | 0.726 → 0.737 |
| Sentence P | 0.021 → 0.021 | 0.050 → 0.050 | 0.029 → 0.029 |
| Words P | 0.165 → 0.165 | 0.207 → 0.207 | 0.097 → 0.097 |
| Words R | 0.675 → 0.675 | 0.697 → 0.697 | 0.868 → 0.868 |
| ROUGE-L F | 0.168 → 0.168 | 0.219 → 0.219 | 0.231 → 0.231 |

沒有數值的題目不計入該指標的平均（Keypoint Precision 在沒講到任何事實時沒有數值）。兩欄的分母或判定規則不同，不能當成系統變好或變差。

## 規則版逐條判定與原分數不同的（6）

- Q6 full K74：None → miss
- Q6 full K75：None → needs_llm
- Q6 bm25_only K74：None → miss
- Q6 bm25_only K75：None → needs_llm
- Q6 agent_tools K74：None → hit
- Q6 agent_tools K75：None → needs_llm

## 算分警告（0）

無
