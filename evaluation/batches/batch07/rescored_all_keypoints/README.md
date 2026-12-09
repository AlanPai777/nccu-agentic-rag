# batch07 重算（rescored_all_keypoints）

重算日期：2026-11-29

指標版本 `2026-11-29.all-keypoints`。同一批系統答案與判定，只有計分方式不同；`batch07` 原本的檔案沒有改。

- run：33 個（`batch07/cases_all.json`）
- 補判的 in_context：70 筆（`batch07/in_context_supplement.json`）
- 這個資料夾裡的 gold.json、prediction.json、trace*.json、judge*.json 是複本（judge.json 併入補判，judge_input.json 是當時給判斷者的原樣）
- 重現：`python evaluation/rescore_batch.py evaluation/batches/batch07 --name <新的資料夾名>`
- 儀表板載入 `dashboard_all.jsonl`

## 各題平均：原版本 → 新版本

| 指標 | B1 bm25_only | B2 agent_tools | B3 full |
|---|---|---|---|
| Sentence R | 0.431 → 0.405 | 0.655 → 0.597 | 0.902 → 0.902 |
| Completeness | 0.363 → 0.354 | 0.603 → 0.549 | 0.776 → 0.776 |
| Hallucination | 0.011 → 0.011 | 0.013 → 0.012 | 0.004 → 0.004 |
| Evidence Support | 0.864 → 0.864 | 0.954 → 0.954 | 0.958 → 0.958 |
| Keypoint F1 | 0.638 → 0.452 | 0.713 → 0.668 | 0.863 → 0.863 |
| Accuracy | 0.357 → 0.340 | 0.531 → 0.468 | 0.785 → 0.785 |
| Sentence P | 0.025 → 0.021 | 0.059 → 0.050 | 0.041 → 0.036 |
| Words P | 0.179 → 0.166 | 0.225 → 0.208 | 0.119 → 0.110 |
| Words R | 0.735 → 0.674 | 0.758 → 0.733 | 0.890 → 0.885 |
| ROUGE-L F | 0.191 → 0.175 | 0.242 → 0.238 | 0.236 → 0.240 |

沒有數值的題目不計入該指標的平均（Keypoint Precision 在沒講到任何事實時沒有數值）。原版本的分母與新版本不同，兩欄不能當成系統變好或變差。

## 規則版逐條判定與原分數不同的（0）

無

## 算分警告（0）

無
