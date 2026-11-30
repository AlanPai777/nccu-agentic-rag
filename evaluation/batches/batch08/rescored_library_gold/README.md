# batch08 重算（rescored_library_gold）

重算日期：2026-11-30

指標版本 `2026-11-29.all-keypoints`。同一批系統答案，用目前的 gold 與登記表，併入補判與改判後重算；`batch08` 原本的檔案沒有改。

- run：33 個
- 補判的 in_context：0 筆（`batch08/in_context_supplement.json`）
- 補判與改判的 keypoint：100 筆（`batch08/judge_supplement.json`）
- 這個資料夾裡的 gold.json、prediction.json、trace*.json、judge*.json 是複本（judge.json 併入補判，judge_input.json 是當時給判斷者的原樣）
- 重現：`python evaluation/rescore_batch.py evaluation/batches/batch08 --name <新的資料夾名>`
- 儀表板載入 `dashboard_all.jsonl`

## 各題平均：原版本 → 新版本

| 指標 | B1 bm25_only | B2 agent_tools | B3 full |
|---|---|---|---|
| Sentence R | 0.402 → 0.377 | 0.483 → 0.455 | 0.863 → 0.871 |
| Completeness | 0.353 → 0.331 | 0.426 → 0.401 | 0.729 → 0.735 |
| Hallucination | 0.011 → 0.010 | 0.004 → 0.003 | 0.004 → 0.011 |
| Evidence Support | 0.827 → 0.827 | 0.894 → 0.894 | 0.957 → 0.957 |
| Keypoint F1 | 0.450 → 0.431 | 0.533 → 0.508 | 0.831 → 0.833 |
| Accuracy | 0.316 → 0.318 | 0.315 → 0.302 | 0.726 → 0.746 |
| Sentence P | 0.021 → 0.021 | 0.052 → 0.052 | 0.030 → 0.030 |
| Words P | 0.165 → 0.165 | 0.209 → 0.209 | 0.098 → 0.098 |
| Words R | 0.674 → 0.674 | 0.701 → 0.701 | 0.868 → 0.868 |
| ROUGE-L F | 0.166 → 0.166 | 0.188 → 0.188 | 0.238 → 0.238 |

沒有數值的題目不計入該指標的平均（Keypoint Precision 在沒講到任何事實時沒有數值）。兩欄的分母或判定規則不同，不能當成系統變好或變差。

## 規則版逐條判定與原分數不同的（79）

- Q4 full K25：None → needs_llm
- Q4 full K26：None → needs_llm
- Q4 full K27：None → needs_llm
- Q5 full K61：None → needs_llm
- Q5 full K62：None → needs_llm
- Q5 full K63：None → needs_llm
- Q5 full K64：None → needs_llm
- Q5 full K65：None → needs_llm
- Q5 full K66：None → needs_llm
- Q6 full K68：None → needs_llm
- Q6 full K69：None → needs_llm
- Q6 full K70：None → needs_llm
- Q6 full K71：None → needs_llm
- Q6 full K72：None → needs_llm
- Q6 full K73：None → needs_llm
- Q6 full K74：None → miss
- Q6 full K75：None → needs_llm
- Q7 full K30：None → needs_llm
- Q8 full K24：None → needs_llm
- Q8 full K25：None → needs_llm
- Q9 full K24：None → needs_llm
- Q10 full K22：miss → hit
- Q10 full K27：None → needs_llm
- Q10 full K28：None → needs_llm
- Q10 full K29：None → needs_llm
- Q10 full K30：None → needs_llm
- Q11 full K22：None → needs_llm
- Q4 bm25_only K25：None → needs_llm
- Q4 bm25_only K26：None → needs_llm
- Q4 bm25_only K27：None → needs_llm
- Q5 bm25_only K61：None → needs_llm
- Q5 bm25_only K62：None → needs_llm
- Q5 bm25_only K63：None → needs_llm
- Q5 bm25_only K64：None → needs_llm
- Q5 bm25_only K65：None → needs_llm
- Q5 bm25_only K66：None → needs_llm
- Q6 bm25_only K68：None → needs_llm
- Q6 bm25_only K69：None → needs_llm
- Q6 bm25_only K70：None → needs_llm
- Q6 bm25_only K71：None → needs_llm
- Q6 bm25_only K72：None → needs_llm
- Q6 bm25_only K73：None → needs_llm
- Q6 bm25_only K74：None → miss
- Q6 bm25_only K75：None → needs_llm
- Q7 bm25_only K30：None → needs_llm
- Q8 bm25_only K24：None → needs_llm
- Q8 bm25_only K25：None → needs_llm
- Q9 bm25_only K24：None → needs_llm
- Q10 bm25_only K27：None → needs_llm
- Q10 bm25_only K28：None → needs_llm
- Q10 bm25_only K29：None → needs_llm
- Q10 bm25_only K30：None → needs_llm
- Q11 bm25_only K22：None → needs_llm
- Q4 agent_tools K25：None → needs_llm
- Q4 agent_tools K26：None → needs_llm
- Q4 agent_tools K27：None → needs_llm
- Q5 agent_tools K61：None → needs_llm
- Q5 agent_tools K62：None → needs_llm
- Q5 agent_tools K63：None → needs_llm
- Q5 agent_tools K64：None → needs_llm
- Q5 agent_tools K65：None → needs_llm
- Q5 agent_tools K66：None → needs_llm
- Q6 agent_tools K68：None → needs_llm
- Q6 agent_tools K69：None → needs_llm
- Q6 agent_tools K70：None → needs_llm
- Q6 agent_tools K71：None → needs_llm
- Q6 agent_tools K72：None → needs_llm
- Q6 agent_tools K73：None → needs_llm
- Q6 agent_tools K74：None → hit
- Q6 agent_tools K75：None → needs_llm
- Q7 agent_tools K30：None → needs_llm
- Q8 agent_tools K24：None → needs_llm
- Q8 agent_tools K25：None → needs_llm
- Q9 agent_tools K24：None → needs_llm
- Q10 agent_tools K27：None → needs_llm
- Q10 agent_tools K28：None → needs_llm
- Q10 agent_tools K29：None → needs_llm
- Q10 agent_tools K30：None → needs_llm
- Q11 agent_tools K22：None → needs_llm

## 算分警告（1）

- Q11 agent_tools：c12：answer_span 不在答案正文裡，這個主張不計入
