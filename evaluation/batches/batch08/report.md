# batch08 跨題報告

- live：True；瀏覽器：True；模型：gemma4:31b-cloud；git：ebe6f4c；建立：2026-11-29T20:18:28+08:00
- 指標版本：2026-11-29.all-keypoints（Context 句子 Recall 由 Claude 判斷，不是字串比對；Sentence Precision 與 Words 指標仍是字串比對，Sentence F1 混合；此版本之前的 Context 數字不能直接比較）
- 限制：每題只跑一次，LLM 有隨機性；現場頁面會隨時間變，`prediction.json` 是系統當時看到的唯一記錄；隔離回推是否真的隔離看每題 `trace.json` 的 judge 註記與稽核結果。

## 總表

| 系統 | Q | 題目 | run | 第幾次 | 狀態 | Completeness | Hallucination | Irrelevance | Sentence R | 有依據比例 | 規則 Accuracy | 不計分 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| full | 1 | 出納組電話 | run08 | 第 6 次（共 6 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 1.00 | 3/3 |  |
| full | 2 | 選課上限 | run02 | 第 2 次（共 2 次） | ok | 0.57 | 0.00 | 0.43 | 0.86 | 0.90 | 3/5 |  |
| full | 3 | 休學申請表下載 | run02 | 第 2 次（共 2 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 0.98 | 2/2 |  |
| full | 4 | 復學 | run02 | 第 2 次（共 2 次） | ok | 0.88 | 0.00 | 0.12 | 0.96 | 0.89 | 5/9 |  |
| full | 5 | 休學 | run02 | 第 2 次（共 2 次） | ok | 0.70 | 0.00 | 0.30 | 0.87 | 0.91 | 12/16 |  |
| full | 6 | 休學加圖書館電話 | run02 | 第 2 次（共 2 次） | ok | 0.48 | 0.00 | 0.52 | 0.79 | 1.00 | 11/23 |  |
| full | 7 | 轉系所 | run03 | 第 3 次（共 3 次） | ok | 0.63 | 0.00 | 0.37 | 0.81 | 0.96 | 4/5 | K10、K11 |
| full | 8 | 退宿保證金 | run03 | 第 3 次（共 3 次） | ok | 0.78 | 0.00 | 0.22 | 0.83 | 1.00 | 6/7 |  |
| full | 9 | 雙主修輔系 | run03 | 第 3 次（共 3 次） | ok | 0.74 | 0.00 | 0.26 | 0.91 | 1.00 | 3/4 |  |
| full | 10 | 出國交換抵免 | run02 | 第 2 次（共 2 次） | ok | 0.58 | 0.04 | 0.38 | 0.65 | 1.00 | 4/9 |  |
| full | 11 | 跨校雙主修 | run03 | 第 3 次（共 3 次） | ok | 0.67 | 0.00 | 0.33 | 0.81 | 0.88 | 3/4 |  |
| bm25_only | 1 | 出納組電話 | run02 | 第 2 次（共 2 次） | ok | 0.00 | 0.00 | 1.00 | 0.33 | 1.00 | 0/3 |  |
| bm25_only | 2 | 選課上限 | run02 | 第 2 次（共 2 次） | ok | 0.00 | 0.00 | 1.00 | 0.00 | 0.67 | 1/5 |  |
| bm25_only | 3 | 休學申請表下載 | run02 | 第 2 次（共 2 次） | ok | 0.00 | 0.00 | 1.00 | 0.00 | 0.67 | 0/2 |  |
| bm25_only | 4 | 復學 | run02 | 第 2 次（共 2 次） | ok | 0.50 | 0.08 | 0.42 | 0.71 | 1.00 | 2/9 |  |
| bm25_only | 5 | 休學 | run02 | 第 2 次（共 2 次） | ok | 0.23 | 0.00 | 0.77 | 0.27 | 0.93 | 1/16 |  |
| bm25_only | 6 | 休學加圖書館電話 | run02 | 第 2 次（共 2 次） | ok | 0.10 | 0.00 | 0.90 | 0.13 | 0.88 | 2/23 |  |
| bm25_only | 7 | 轉系所 | run02 | 第 2 次（共 2 次） | ok | 0.67 | 0.00 | 0.33 | 0.81 | 0.95 | 5/5 | K10、K11 |
| bm25_only | 8 | 退宿保證金 | run02 | 第 2 次（共 2 次） | ok | 0.61 | 0.00 | 0.39 | 0.65 | 0.90 | 3/7 |  |
| bm25_only | 9 | 雙主修輔系 | run02 | 第 2 次（共 2 次） | ok | 0.70 | 0.00 | 0.30 | 0.83 | 0.87 | 2/4 |  |
| bm25_only | 10 | 出國交換抵免 | run02 | 第 2 次（共 2 次） | ok | 0.50 | 0.04 | 0.46 | 0.50 | 1.00 | 2/9 |  |
| bm25_only | 11 | 跨校雙主修 | run02 | 第 2 次（共 2 次） | ok | 0.57 | 0.00 | 0.43 | 0.19 | 0.24 | 3/4 |  |
| agent_tools | 1 | 出納組電話 | run02 | 第 2 次（共 2 次） | ok | 0.67 | 0.00 | 0.33 | 0.67 | 1.00 | 1/3 |  |
| agent_tools | 2 | 選課上限 | run02 | 第 2 次（共 2 次） | ok | 0.00 | 0.00 | 1.00 | 0.00 | 0.73 | 0/5 |  |
| agent_tools | 3 | 休學申請表下載 | run02 | 第 2 次（共 2 次） | ok | 0.00 | 0.00 | 1.00 | 0.00 | 0.68 | 0/2 |  |
| agent_tools | 4 | 復學 | run02 | 第 2 次（共 2 次） | ok | 0.25 | 0.04 | 0.71 | 0.29 | 0.82 | 1/9 |  |
| agent_tools | 5 | 休學 | run02 | 第 2 次（共 2 次） | ok | 0.18 | 0.00 | 0.82 | 0.20 | 0.91 | 1/16 |  |
| agent_tools | 6 | 休學加圖書館電話 | run02 | 第 2 次（共 2 次） | ok | 0.21 | 0.00 | 0.79 | 0.25 | 0.91 | 6/23 |  |
| agent_tools | 7 | 轉系所 | run02 | 第 2 次（共 2 次） | ok | 0.78 | 0.00 | 0.22 | 0.81 | 0.97 | 4/5 | K10、K11 |
| agent_tools | 8 | 退宿保證金 | run02 | 第 2 次（共 2 次） | ok | 0.61 | 0.00 | 0.39 | 0.61 | 0.85 | 3/7 |  |
| agent_tools | 9 | 雙主修輔系 | run02 | 第 2 次（共 2 次） | ok | 0.65 | 0.00 | 0.35 | 0.83 | 1.00 | 2/4 |  |
| agent_tools | 10 | 出國交換抵免 | run02 | 第 2 次（共 2 次） | ok | 0.58 | 0.00 | 0.42 | 0.65 | 1.00 | 2/9 |  |
| agent_tools | 11 | 跨校雙主修 | run02 | 第 2 次（共 2 次） | ok | 0.76 | 0.00 | 0.24 | 1.00 | 0.95 | 3/4 |  |

- **第幾次**：這題用的 run 是第幾次 live 真實 run（只算 live 開的 run；每個 run 保留在 `evaluation/<題>/runs/`）。同一題多次跑的原因見下面「每題」。每題報告用的是該題最新的**成功**的 live run（最新的重跑失敗時沿用較早成功的那次），之前的 run 都保留。第 1 次以外是重跑：Q1 共 5 次 live run（run02–run06，batch01–batch05）是修聯絡人索引與頁尾問題的過程中逐次跑的（run01 是 live 關的早期 run，不算）；Q7、Q11 在 F36、F37 修好後重跑，Q8、Q9 第一次因 F35 出錯、修好後重跑（原因見 plan 的 F35–F39 與下面各題）。
- 每題用哪個 run、指標版本：2026-11-29.all-keypoints；Q1 等不在這批 manifest 裡的題目來自 `cases_all.json`。各題的 run 不一定同一次跑（有重跑的題目用重跑的 run，見 manifest 的 reruns）。
- 規則 Accuracy 與 Claude 判斷的 Completeness 是兩個獨立判斷；已知規則版有樓層與分機的誤判（議題 F34、F38），數字偏低。
- 「不計分」欄是 gold 標了 excluded 的 keypoint（議題 F39），不進任何分母。

## 每題

### Q1 cashier_contact — ok（run08，22.7 秒）
- 第幾次：第 6 次（共 6 次）：run02 ok、run03 ok、run04 ok、run05 ok、run06 ok、run08 ok（用這個）；另有 1 個 live 關的早期 run 不算
- 階段 3 已算分：Completeness 1.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q2 course_limit — ok（run02，64.9 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.5714、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×2、live_same×3

### Q3 leave_form_download — ok（run02，70.7 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 1.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×7、live_same×2

### Q4 resumption — ok（run02，94.5 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.875、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K15", "rule": "wrong", "claude": "relevant", "claude_reason": "答案給王組長 63273、鄧編審 63277，兩組正確（另有一組「陳助教 63289」配錯，63289 是黃盈儒；本 keypoint 只要求任一位正確，使用者決定 batch08 判 relevant）", "rule_detail": {}}
- disagreement：{"keypoint": "K17", "rule": "wrong", "claude": "relevant", "claude_reason": "答案寫盧翠婷組長 63010", "rule_detail": {}}
- disagreement：{"keypoint": "K18", "rule": "miss", "claude": "relevant", "claude_reason": "答案寫生僑組行政大樓 3 樓", "rule_detail": {}}
- disagreement：{"keypoint": "K20", "rule": "miss", "claude": "relevant", "claude_reason": "答案寫國合處行政大樓 8 樓", "rule_detail": {}}
- 現場讀取：live_changed×7、live_same×5

### Q5 leave_of_absence — ok（run02，85.8 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.7、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K49", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：王組長 63273", "rule_detail": {}}
- disagreement：{"keypoint": "K51", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：劉桂芬 62120", "rule_detail": {}}
- disagreement：{"keypoint": "K53", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：趙紀綱 62500", "rule_detail": {}}
- disagreement：{"keypoint": "K57", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：蔡炎龍 62200", "rule_detail": {}}
- 現場讀取：live_changed×7、live_same×5

### Q6 leave_and_library_phone — ok（run02，152.6 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.4776、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K51", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：劉桂芬、余淑娟", "rule_detail": {}}
- disagreement：{"keypoint": "K53", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：趙紀綱 62500", "rule_detail": {}}
- disagreement：{"keypoint": "K55", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：盧翠婷 63010", "rule_detail": {}}
- 現場讀取：live_changed×7、live_same×6

### Q7 master_transfer — ok（run03，58.8 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.6296、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 不計分：K10（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 relevant）
- 不計分：K11（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 relevant）
- 現場讀取：live_changed×1、live_same×2

### Q8 dorm_deposit — ok（run03，65.8 秒）
- 第幾次：第 3 次（共 3 次）：run01 error、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.7826、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×2、live_same×2

### Q9 master_double_major — ok（run03，52.2 秒）
- 第幾次：第 3 次（共 3 次）：run01 error、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.7391、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K23", "rule": "miss", "claude": "relevant", "claude_reason": "答案：行政大樓 4 樓", "rule_detail": {}}
- 現場讀取：live_changed×2、live_same×1

### Q10 overseas_exchange_credit — ok（run02，73.0 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.5769、Hallucination 0.0385；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×5、live_same×1

### Q11 cross_school_double_major — ok（run03，67.5 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.6667、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K21", "rule": "miss", "claude": "relevant", "claude_reason": "答案：行政大樓四樓", "rule_detail": {}}
- 現場讀取：live_changed×2、live_same×1

### Q1 cashier_contact（bm25_only） — ok（run02，217.4 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "claude", "context_quote": "總機電話：02-29393091", "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded":
- 現場讀取：live_changed×1、live_new×1、live_same×1、snapshot_fallback×2

### Q2 course_limit（bm25_only） — ok（run02，22.3 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verd
- disagreement：{"keypoint": "K7", "rule": "hit", "claude": "irrelevant", "claude_reason": "答案沒有給這項學分規定", "rule_detail": {"matched_expressions": ["10學分"]}}
- 現場讀取：live_changed×1、live_same×4

### Q3 leave_form_download（bm25_only） — ok（run02，28.5 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verd
- 現場讀取：live_changed×5

### Q4 resumption（bm25_only） — ok（run02，22.5 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.5、Hallucination 0.0833；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×5

### Q5 leave_of_absence（bm25_only） — ok（run02，24.0 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.2333、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K50", "rule": "miss", "claude": "relevant", "claude_reason": "答案寫辦理地點行政大樓四樓（註冊組）", "rule_detail": {}}
- 現場讀取：live_changed×1、live_same×4

### Q6 leave_and_library_phone（bm25_only） — ok（run02，44.5 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.1045、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×2、live_same×3

### Q7 master_transfer（bm25_only） — ok（run02，34.1 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.6667、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 不計分：K10（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 不計分：K11（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 現場讀取：live_changed×3、live_same×2

### Q8 dorm_deposit（bm25_only） — ok（run02，69.2 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.6087、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×5

### Q9 master_double_major（bm25_only） — ok（run02，27.1 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.6957、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1、live_same×4

### Q10 overseas_exchange_credit（bm25_only） — ok（run02，61.9 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.5、Hallucination 0.0385；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1、live_same×4

### Q11 cross_school_double_major（bm25_only） — ok（run02，27.2 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.5714、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K21", "rule": "miss", "claude": "relevant", "claude_reason": "答案：行政大樓四樓", "rule_detail": {}}
- 現場讀取：live_changed×2、live_same×3

### Q1 cashier_contact（agent_tools） — ok（run02，31.1 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.6667、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K2", "rule": "wrong", "claude": "relevant", "claude_reason": "答案給分機 62120，與官網頁尾一致", "rule_detail": {"matched_expressions": ["62120"], "wrong": {"disallowed": [], "unknown_values": ["160512"]}}}

### Q2 course_limit（agent_tools） — ok（run02，91.0 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verd
- 現場讀取：live_same×2

### Q3 leave_form_download（agent_tools） — ok（run02，63.9 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verd
- 現場讀取：live_changed×1

### Q4 resumption（agent_tools） — ok（run02，26.6 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.25、Hallucination 0.0417；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q5 leave_of_absence（agent_tools） — ok（run02，32.1 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.1833、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q6 leave_and_library_phone（agent_tools） — ok（run02，92.5 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.209、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "claude", "context_quote": "得由學校一次核准一學期至二學年", "stated_correctly": false, "grounded": fal
- 現場讀取：live_changed×1、live_same×4

### Q7 master_transfer（agent_tools） — ok（run02，31.2 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.7778、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 不計分：K10（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 不計分：K11（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- disagreement：{"keypoint": "K28", "rule": "miss", "claude": "relevant", "claude_reason": "答案：行政大樓四樓", "rule_detail": {}}
- 現場讀取：live_changed×1

### Q8 dorm_deposit（agent_tools） — ok（run02，27.7 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.6087、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q9 master_double_major（agent_tools） — ok（run02，32.5 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.6522、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q10 overseas_exchange_credit（agent_tools） — ok（run02，37.9 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.5769、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×2

### Q11 cross_school_double_major（agent_tools） — ok（run02，27.8 秒）
- 第幾次：第 2 次（共 2 次）：run01 ok、run02 ok（用這個）
- 階段 3 已算分：Completeness 0.7619、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- warning：c12：answer_span 不在答案正文裡，這個主張不計入
- disagreement：{"keypoint": "K21", "rule": "miss", "claude": "relevant", "claude_reason": "答案：行政大樓四樓", "rule_detail": {}}
- 現場讀取：live_changed×1、live_same×1

## live 與轉址觀察（F19）

- 全批現場讀取狀態：live_changed×63、live_new×1、live_same×77、snapshot_fallback×2
- 走到轉址的頁面：沒有（預期：只有第 1 題與提到出納組的第 8 題可能走到總務處人員頁）
- 渲染（Chromium）次數沒有寫進 prediction；要看見它，請讀 `logs/Qxx.log`（已開 `LIVE_LOG=info`）。
