# batch09 跨題報告

- live：True；瀏覽器：True；模型：gemma4:31b-cloud；git：ea628e9；建立：2026-11-30T15:18:21+08:00
- 指標版本：2026-11-29.all-keypoints（Context 句子 Recall 由 Claude 判斷，不是字串比對；Sentence Precision 與 Words 指標仍是字串比對，Sentence F1 混合；此版本之前的 Context 數字不能直接比較）
- 限制：每題只跑一次，LLM 有隨機性；現場頁面會隨時間變，`prediction.json` 是系統當時看到的唯一記錄；隔離回推是否真的隔離看每題 `trace.json` 的 judge 註記與稽核結果。

- 重跑（2026-11-30，git ea628e9）：Q7。理由：Ollama 連線失敗。這些題用重跑的新 run（失敗的重跑除外，見每題的 attempts）；舊的 run 都保留

## 總表

| 系統 | Q | 題目 | run | 第幾次 | 狀態 | Completeness | Hallucination | Irrelevance | Sentence R | 有依據比例 | 規則 Accuracy | 不計分 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| full | 1 | 出納組電話 | run10 | 第 7 次（共 7 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 1.00 | 3/3 |  |
| full | 2 | 選課上限 | run03 | 第 3 次（共 3 次） | ok | 0.43 | 0.00 | 0.57 | 0.86 | 0.89 | 3/5 |  |
| full | 3 | 休學申請表下載 | run03 | 第 3 次（共 3 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 0.97 | 2/2 |  |
| full | 4 | 復學 | run03 | 第 3 次（共 3 次） | ok | 0.89 | 0.00 | 0.11 | 0.96 | 0.94 | 7/9 |  |
| full | 5 | 休學 | run03 | 第 3 次（共 3 次） | ok | 0.68 | 0.00 | 0.32 | 0.88 | 0.97 | 11/16 |  |
| full | 6 | 休學加圖書館電話 | run03 | 第 3 次（共 3 次） | ok | 0.59 | 0.00 | 0.41 | 0.81 | 0.95 | 12/23 |  |
| full | 7 | 轉系所 | run05 | 第 5 次（共 5 次） | ok | 0.71 | 0.00 | 0.29 | 0.82 | 0.96 | 3/5 | K10、K11 |
| full | 8 | 退宿保證金 | run04 | 第 4 次（共 4 次） | ok | 0.72 | 0.00 | 0.28 | 0.84 | 0.96 | 5/7 |  |
| full | 9 | 雙主修輔系 | run04 | 第 4 次（共 4 次） | ok | 0.79 | 0.00 | 0.21 | 0.92 | 0.95 | 4/4 |  |
| full | 10 | 出國交換抵免 | run03 | 第 3 次（共 3 次） | ok | 0.57 | 0.03 | 0.40 | 0.63 | 0.96 | 3/9 |  |
| full | 11 | 跨校雙主修 | run04 | 第 4 次（共 4 次） | ok | 0.73 | 0.00 | 0.27 | 0.82 | 0.95 | 3/4 |  |
| bm25_only | 1 | 出納組電話 | run03 | 第 3 次（共 3 次） | ok | 0.00 | 0.00 | 1.00 | 0.33 | 0.75 | 0/3 |  |
| bm25_only | 2 | 選課上限 | run03 | 第 3 次（共 3 次） | ok | 0.00 | 0.00 | 1.00 | 0.00 | 1.00 | 1/5 |  |
| bm25_only | 3 | 休學申請表下載 | run03 | 第 3 次（共 3 次） | ok | 0.00 | 0.00 | 1.00 | 0.00 | 0.64 | 0/2 |  |
| bm25_only | 4 | 復學 | run03 | 第 3 次（共 3 次） | ok | 0.48 | 0.07 | 0.44 | 0.63 | 0.97 | 2/9 |  |
| bm25_only | 5 | 休學 | run03 | 第 3 次（共 3 次） | ok | 0.23 | 0.00 | 0.77 | 0.24 | 0.97 | 2/16 |  |
| bm25_only | 6 | 休學加圖書館電話 | run03 | 第 3 次（共 3 次） | ok | 0.05 | 0.00 | 0.95 | 0.11 | 0.88 | 1/23 |  |
| bm25_only | 7 | 轉系所 | run03 | 第 3 次（共 3 次） | ok | 0.75 | 0.00 | 0.25 | 0.82 | 0.87 | 5/5 | K10、K11 |
| bm25_only | 8 | 退宿保證金 | run03 | 第 3 次（共 3 次） | ok | 0.60 | 0.00 | 0.40 | 0.60 | 0.94 | 3/7 |  |
| bm25_only | 9 | 雙主修輔系 | run03 | 第 3 次（共 3 次） | ok | 0.62 | 0.00 | 0.38 | 0.75 | 1.00 | 2/4 |  |
| bm25_only | 10 | 出國交換抵免 | run03 | 第 3 次（共 3 次） | ok | 0.37 | 0.03 | 0.60 | 0.43 | 1.00 | 2/9 |  |
| bm25_only | 11 | 跨校雙主修 | run03 | 第 3 次（共 3 次） | ok | 0.55 | 0.00 | 0.45 | 0.23 | 0.42 | 4/4 |  |
| agent_tools | 1 | 出納組電話 | run03 | 第 3 次（共 3 次） | ok | 0.67 | 0.00 | 0.33 | 0.67 | 0.83 | 1/3 |  |
| agent_tools | 2 | 選課上限 | run03 | 第 3 次（共 3 次） | ok | 0.71 | 0.00 | 0.29 | 0.71 | 1.00 | 3/5 |  |
| agent_tools | 3 | 休學申請表下載 | run03 | 第 3 次（共 3 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 0.90 | 2/2 |  |
| agent_tools | 4 | 復學 | run03 | 第 3 次（共 3 次） | ok | 0.26 | 0.04 | 0.70 | 0.30 | 0.78 | 1/9 |  |
| agent_tools | 5 | 休學 | run03 | 第 3 次（共 3 次） | ok | 0.15 | 0.00 | 0.85 | 0.18 | 0.89 | 1/16 |  |
| agent_tools | 6 | 休學加圖書館電話 | run03 | 第 3 次（共 3 次） | ok | 0.15 | 0.00 | 0.85 | 0.23 | 0.93 | 6/23 |  |
| agent_tools | 7 | 轉系所 | run03 | 第 3 次（共 3 次） | ok | 0.68 | 0.00 | 0.32 | 0.82 | 0.88 | 4/5 | K10、K11 |
| agent_tools | 8 | 退宿保證金 | run03 | 第 3 次（共 3 次） | ok | 0.56 | 0.00 | 0.44 | 0.56 | 0.86 | 3/7 |  |
| agent_tools | 9 | 雙主修輔系 | run03 | 第 3 次（共 3 次） | ok | 0.58 | 0.00 | 0.42 | 0.79 | 0.95 | 2/4 |  |
| agent_tools | 10 | 出國交換抵免 | run03 | 第 3 次（共 3 次） | ok | 0.47 | 0.03 | 0.50 | 0.50 | 0.85 | 2/9 |  |
| agent_tools | 11 | 跨校雙主修 | run03 | 第 3 次（共 3 次） | ok | 0.64 | 0.05 | 0.32 | 0.55 | 0.65 | 3/4 |  |

- **第幾次**：這題用的 run 是第幾次 live 真實 run（只算 live 開的 run；每個 run 保留在 `evaluation/<題>/runs/`）。同一題多次跑的原因見下面「每題」。每題報告用的是該題最新的**成功**的 live run（最新的重跑失敗時沿用較早成功的那次），之前的 run 都保留。第 1 次以外是重跑：Q1 共 5 次 live run（run02–run06，batch01–batch05）是修聯絡人索引與頁尾問題的過程中逐次跑的（run01 是 live 關的早期 run，不算）；Q7、Q11 在 F36、F37 修好後重跑，Q8、Q9 第一次因 F35 出錯、修好後重跑（原因見 plan 的 F35–F39 與下面各題）。
- 每題用哪個 run、指標版本：2026-11-29.all-keypoints；Q1 等不在這批 manifest 裡的題目來自 `cases_all.json`。各題的 run 不一定同一次跑（有重跑的題目用重跑的 run，見 manifest 的 reruns）。
- 規則 Accuracy 與 Claude 判斷的 Completeness 是兩個獨立判斷；已知規則版有樓層與分機的誤判（議題 F34、F38），數字偏低。
- 「不計分」欄是 gold 標了 excluded 的 keypoint（議題 F39），不進任何分母。

## 每題

### Q1 cashier_contact — ok（run10，23.8 秒）
- 第幾次：第 7 次（共 7 次）：run02 ok、run03 ok、run04 ok、run05 ok、run06 ok、run08 ok、run10 ok（用這個）；另有 1 個 live 關的早期 run 不算
- 階段 3 已算分：Completeness 1.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q2 course_limit — ok（run03，51.1 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.4286、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×3、live_same×3

### Q3 leave_form_download — ok（run03，73.0 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 1.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×7、live_same×2

### Q4 resumption — ok（run03，112.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.8889、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K15", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：王組長 分機 63273 / 。     *   王組長 分機 63273 3.", "rule_detail": {}}
- disagreement：{"keypoint": "K17", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：盧翠婷（組長）分機 63010", "rule_detail": {}}
- 現場讀取：live_changed×7、live_same×5

### Q5 leave_of_absence — ok（run03，85.2 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.6818、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K51", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：余淑娟（一級行政組員）分機 62123", "rule_detail": {}}
- disagreement：{"keypoint": "K53", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：趙紀綱（組長）分機 62500", "rule_detail": {}}
- disagreement：{"keypoint": "K55", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：盧翠婷（組長）分機 63010", "rule_detail": {}}
- disagreement：{"keypoint": "K57", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：蔡炎龍（中心主任）分機 62200", "rule_detail": {}}
- 現場讀取：live_changed×7、live_same×5

### Q6 leave_and_library_phone — ok（run03，234.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.589、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "claude", "context_quote": "得由學校一次核准一學期至二學年。休學累計以二學年為原則，", "stated_correctly": false, "g
- disagreement：{"keypoint": "K49", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：承辦人受理：    * 聯絡人：王組長 分機 63273 / 註冊組組長核決：    * 聯絡人：王組長 分機 63273", "rule_detail": {}}
- disagreement：{"keypoint": "K51", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：聯絡人：劉桂芬（組長）分機 62120", "rule_detail": {}}
- disagreement：{"keypoint": "K53", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：聯絡人：趙紀綱（住宿組組長）分機 62500", "rule_detail": {}}
- disagreement：{"keypoint": "K57", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：原資中心聯絡人：蔡炎龍（中心主任）分機 62200", "rule_detail": {}}
- 現場讀取：live_changed×14、live_same×9

### Q7 master_transfer — ok（run05，46.3 秒）
- 第幾次：第 5 次（共 5 次）：run01 ok、run02 ok、run03 ok、run04 error、run05 ok（用這個）
- 重跑（2026-11-30，git ea628e9）：Ollama 連線失敗；舊的 run 都保留
- 階段 3 已算分：Completeness 0.7143、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 不計分：K10（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 relevant）
- 不計分：K11（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 relevant）
- disagreement：{"keypoint": "K28", "rule": "miss", "claude": "relevant", "claude_reason": "答案：辦理地點： 行政大樓 4 樓", "rule_detail": {}}
- 現場讀取：live_changed×1、live_same×2

### Q8 dorm_deposit — ok（run04，65.9 秒）
- 第幾次：第 4 次（共 4 次）：run01 error、run02 ok、run03 ok、run04 ok（用這個）
- 階段 3 已算分：Completeness 0.72、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×2、live_same×2

### Q9 master_double_major — ok（run04，63.0 秒）
- 第幾次：第 4 次（共 4 次）：run01 error、run02 ok、run03 ok、run04 ok（用這個）
- 階段 3 已算分：Completeness 0.7917、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×2、live_same×1

### Q10 overseas_exchange_credit — ok（run03，63.1 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.5667、Hallucination 0.0333；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K20", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：王組長 分機 63273 / 鄧編審 分機 63277", "rule_detail": {}}
- disagreement：{"keypoint": "K21", "rule": "miss", "claude": "relevant", "claude_reason": "答案：地點：行政大樓 4 樓", "rule_detail": {}}
- 現場讀取：live_changed×5、live_same×1

### Q11 cross_school_double_major — ok（run04，61.9 秒）
- 第幾次：第 4 次（共 4 次）：run01 ok、run02 ok、run03 ok、run04 ok（用這個）
- 階段 3 已算分：Completeness 0.7273、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K21", "rule": "miss", "claude": "relevant", "claude_reason": "答案：辦理地點：行政大樓 4 樓。", "rule_detail": {}}
- 現場讀取：live_changed×2、live_same×1

### Q1 cashier_contact（bm25_only） — ok（run03，216.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "claude", "context_quote": "w 總機電話：02-29393091 緊急事件通聯窗口（24小時", "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": fa
- 現場讀取：live_changed×1、live_new×1、live_same×1、snapshot_fallback×2

### Q2 course_limit（bm25_only） — ok（run03，21.2 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verd
- disagreement：{"keypoint": "K7", "rule": "hit", "claude": "irrelevant", "claude_reason": "「10 學分」是博士班上限，不是第四學年下限（同 batch08）", "rule_detail": {"matched_expressions": ["10學分"]}}
- 現場讀取：live_changed×1、live_same×4

### Q3 leave_form_download（bm25_only） — ok（run03，34.8 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verd
- 現場讀取：live_changed×5

### Q4 resumption（bm25_only） — ok（run03，28.0 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.4815、Hallucination 0.0741；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×5

### Q5 leave_of_absence（bm25_only） — ok（run03，28.5 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.2273、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1、live_same×4

### Q6 leave_and_library_phone（bm25_only） — ok（run03，32.8 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.0548、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "claude", "context_quote": "，學生可一次申請1學期至4學期，申請之程序應先經學系所同", "stated_correctly": false, "g
- 現場讀取：live_changed×2、live_same×3

### Q7 master_transfer（bm25_only） — ok（run03，24.7 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.75、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 不計分：K10（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 不計分：K11（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 現場讀取：live_changed×3、live_same×2

### Q8 dorm_deposit（bm25_only） — ok（run03，64.1 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.6、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×5

### Q9 master_double_major（bm25_only） — ok（run03，31.8 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.625、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1、live_same×4

### Q10 overseas_exchange_credit（bm25_only） — ok（run03，66.2 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.3667、Hallucination 0.0333；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1、live_same×4

### Q11 cross_school_double_major（bm25_only） — ok（run03，31.2 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.5455、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×2、live_same×3

### Q1 cashier_contact（agent_tools） — ok（run03，26.7 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.6667、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K2", "rule": "wrong", "claude": "relevant", "claude_reason": "答案：分機 62120", "rule_detail": {"matched_expressions": ["62120"], "wrong": {"disallowed": [], "unknown_values": ["160512"]}}}

### Q2 course_limit（agent_tools） — ok（run03，73.6 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.7143、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict
- 現場讀取：live_same×3

### Q3 leave_form_download（agent_tools） — ok（run03，40.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 1.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1

### Q4 resumption（agent_tools） — ok（run03，36.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.2593、Hallucination 0.037；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q5 leave_of_absence（agent_tools） — ok（run03，29.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.1515、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "claude", "context_quote": "得由學校一次核准一學期至二學年。休學累計以二\n學年為原則，", "stated_correctly": false, 
- 現場讀取：live_same×1

### Q6 leave_and_library_phone（agent_tools） — ok（run03，70.8 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.1507、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "claude", "context_quote": "得由學校一次核准一學期至二學年。休學累計以二\n學年為原則，", "stated_correctly": false, 
- disagreement：{"keypoint": "K62", "rule": "wrong", "claude": "irrelevant", "claude_reason": "答案沒有寫到這件事", "rule_detail": {}}
- disagreement：{"keypoint": "K67", "rule": "wrong", "claude": "irrelevant", "claude_reason": "給的是達賢圖四樓服務櫃檯 82377057，不是 gold 的 82377017（同 batch08）", "rule_detail": {}}
- 現場讀取：live_same×4

### Q7 master_transfer（agent_tools） — ok（run03，24.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.6786、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 不計分：K10（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 不計分：K11（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- disagreement：{"keypoint": "K28", "rule": "miss", "claude": "relevant", "claude_reason": "答案：辦理地點：行政大樓四樓", "rule_detail": {}}
- 現場讀取：live_changed×1

### Q8 dorm_deposit（agent_tools） — ok（run03，28.1 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.56、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q9 master_double_major（agent_tools） — ok（run03，33.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.5833、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q10 overseas_exchange_credit（agent_tools） — ok（run03，62.4 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.4667、Hallucination 0.0333；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×2

### Q11 cross_school_double_major（agent_tools） — ok（run03，29.7 秒）
- 第幾次：第 3 次（共 3 次）：run01 ok、run02 ok、run03 ok（用這個）
- 階段 3 已算分：Completeness 0.6364、Hallucination 0.0455；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K21", "rule": "miss", "claude": "relevant", "claude_reason": "答案：辦理地點：行政大樓四樓。", "rule_detail": {}}
- 現場讀取：live_changed×1、live_same×1

## live 與轉址觀察（F19）

- 全批現場讀取狀態：live_changed×70、live_new×1、live_same×81、snapshot_fallback×2
- 走到轉址的頁面：沒有（預期：只有第 1 題與提到出納組的第 8 題可能走到總務處人員頁）
- 渲染（Chromium）次數沒有寫進 prediction；要看見它，請讀 `logs/Qxx.log`（已開 `LIVE_LOG=info`）。
