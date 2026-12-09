# batch07 跨題報告

- live：True；瀏覽器：True；模型：gemma4:31b-cloud；git：1796a95；建立：2026-11-23T21:05:38+08:00
- 指標版本：2026-11-15.excluded-keypoints（Context 句子 Recall 由 Claude 判斷，不是字串比對；Sentence Precision 與 Words 指標仍是字串比對，Sentence F1 混合；此版本之前的 Context 數字不能直接比較）
- 限制：每題只跑一次，LLM 有隨機性；現場頁面會隨時間變，`prediction.json` 是系統當時看到的唯一記錄；隔離回推是否真的隔離看每題 `trace.json` 的 judge 註記與稽核結果。

## 總表

| 系統 | Q | 題目 | run | 第幾次 | 狀態 | Completeness | Hallucination | Irrelevance | Sentence R | 有依據比例 | 規則 Accuracy | 不計分 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| full | 1 | 出納組電話 | run06 | 第 5 次（共 5 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 1.00 | 3/3 |  |
| full | 2 | 選課上限 | run01 | 第 1 次（共 1 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 0.95 | 5/5 |  |
| full | 3 | 休學申請表下載 | run01 | 第 1 次（共 1 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 0.97 | 2/2 |  |
| full | 4 | 復學 | run01 | 第 1 次（共 1 次） | ok | 0.88 | 0.00 | 0.12 | 1.00 | 1.00 | 7/9 |  |
| full | 5 | 休學 | run01 | 第 1 次（共 1 次） | ok | 0.68 | 0.00 | 0.32 | 0.88 | 0.95 | 10/16 |  |
| full | 6 | 休學加圖書館電話 | run01 | 第 1 次（共 1 次） | ok | 0.51 | 0.00 | 0.49 | 0.79 | 1.00 | 14/23 |  |
| full | 7 | 轉系所 | run02 | 第 2 次（共 2 次） | ok | 0.63 | 0.00 | 0.37 | 0.96 | 0.89 | 5/5 | K10、K11 |
| full | 8 | 退宿保證金 | run02 | 第 2 次（共 2 次） | ok | 0.78 | 0.00 | 0.22 | 0.83 | 1.00 | 4/7 |  |
| full | 9 | 雙主修輔系 | run02 | 第 2 次（共 2 次） | ok | 0.74 | 0.00 | 0.26 | 0.91 | 0.95 | 3/4 |  |
| full | 10 | 出國交換抵免 | run01 | 第 1 次（共 1 次） | ok | 0.65 | 0.04 | 0.31 | 0.73 | 0.96 | 5/9 |  |
| full | 11 | 跨校雙主修 | run02 | 第 2 次（共 2 次） | ok | 0.67 | 0.00 | 0.33 | 0.81 | 0.86 | 3/4 |  |
| bm25_only | 1 | 出納組電話 | run01 | 第 1 次（共 1 次） | ok | 0.00 | 0.00 | 1.00 | 0.50 | 1.00 | 0/2 |  |
| bm25_only | 2 | 選課上限 | run01 | 第 1 次（共 1 次） | ok | 0.00 | 0.00 | 1.00 | 0.00 | 0.67 | 1/5 |  |
| bm25_only | 3 | 休學申請表下載 | run01 | 第 1 次（共 1 次） | ok | 0.00 | 0.00 | 1.00 | 0.00 | 0.73 | 0/2 |  |
| bm25_only | 4 | 復學 | run01 | 第 1 次（共 1 次） | ok | 0.58 | 0.08 | 0.33 | 0.71 | 0.96 | 2/9 |  |
| bm25_only | 5 | 休學 | run01 | 第 1 次（共 1 次） | ok | 0.33 | 0.00 | 0.67 | 0.35 | 0.96 | 2/7 |  |
| bm25_only | 6 | 休學加圖書館電話 | run01 | 第 1 次（共 1 次） | ok | 0.13 | 0.00 | 0.87 | 0.19 | 0.84 | 1/14 |  |
| bm25_only | 7 | 轉系所 | run01 | 第 1 次（共 1 次） | ok | 0.70 | 0.00 | 0.30 | 0.78 | 0.91 | 5/5 | K10、K11 |
| bm25_only | 8 | 退宿保證金 | run01 | 第 1 次（共 1 次） | ok | 0.65 | 0.00 | 0.35 | 0.65 | 1.00 | 3/7 |  |
| bm25_only | 9 | 雙主修輔系 | run01 | 第 1 次（共 1 次） | ok | 0.48 | 0.00 | 0.52 | 0.83 | 1.00 | 2/4 |  |
| bm25_only | 10 | 出國交換抵免 | run01 | 第 1 次（共 1 次） | ok | 0.50 | 0.04 | 0.46 | 0.50 | 1.00 | 2/9 |  |
| bm25_only | 11 | 跨校雙主修 | run01 | 第 1 次（共 1 次） | ok | 0.62 | 0.00 | 0.38 | 0.24 | 0.44 | 4/4 |  |
| agent_tools | 1 | 出納組電話 | run01 | 第 1 次（共 1 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 1.00 | 1/2 |  |
| agent_tools | 2 | 選課上限 | run01 | 第 1 次（共 1 次） | ok | 0.71 | 0.00 | 0.29 | 0.71 | 1.00 | 3/5 |  |
| agent_tools | 3 | 休學申請表下載 | run01 | 第 1 次（共 1 次） | ok | 1.00 | 0.00 | 0.00 | 1.00 | 1.00 | 2/2 |  |
| agent_tools | 4 | 復學 | run01 | 第 1 次（共 1 次） | ok | 0.39 | 0.06 | 0.56 | 0.44 | 0.88 | 1/4 |  |
| agent_tools | 5 | 休學 | run01 | 第 1 次（共 1 次） | ok | 0.25 | 0.00 | 0.75 | 0.27 | 1.00 | 1/5 |  |
| agent_tools | 6 | 休學加圖書館電話 | run01 | 第 1 次（共 1 次） | ok | 0.18 | 0.00 | 0.82 | 0.27 | 0.89 | 2/12 |  |
| agent_tools | 7 | 轉系所 | run01 | 第 1 次（共 1 次） | ok | 0.70 | 0.00 | 0.30 | 0.81 | 1.00 | 4/5 | K10、K11 |
| agent_tools | 8 | 退宿保證金 | run01 | 第 1 次（共 1 次） | ok | 0.67 | 0.00 | 0.33 | 0.67 | 1.00 | 3/5 |  |
| agent_tools | 9 | 雙主修輔系 | run01 | 第 1 次（共 1 次） | ok | 0.57 | 0.00 | 0.43 | 0.83 | 0.93 | 2/4 |  |
| agent_tools | 10 | 出國交換抵免 | run01 | 第 1 次（共 1 次） | ok | 0.50 | 0.04 | 0.46 | 0.58 | 1.00 | 2/9 |  |
| agent_tools | 11 | 跨校雙主修 | run01 | 第 1 次（共 1 次） | ok | 0.67 | 0.05 | 0.29 | 0.62 | 0.79 | 4/4 |  |

- **第幾次**：這題用的 run 是第幾次 live 真實 run（只算 live 開的 run；每個 run 保留在 `evaluation/<題>/runs/`）。同一題多次跑的原因見下面「每題」。每題報告用的是該題最新的**成功**的 live run（最新的重跑失敗時沿用較早成功的那次），之前的 run 都保留。第 1 次以外是重跑：Q1 共 5 次 live run（run02–run06，batch01–batch05）是修聯絡人索引與頁尾問題的過程中逐次跑的（run01 是 live 關的早期 run，不算）；Q7、Q11 在 F36、F37 修好後重跑，Q8、Q9 第一次因 F35 出錯、修好後重跑（原因見 plan 的 F35–F39 與下面各題）。
- 每題用哪個 run、指標版本：2026-11-15.excluded-keypoints；Q1 等不在這批 manifest 裡的題目來自 `cases_all.json`。各題的 run 不一定同一次跑（有重跑的題目用重跑的 run，見 manifest 的 reruns）。
- 規則 Accuracy 與 Claude 判斷的 Completeness 是兩個獨立判斷；已知規則版有樓層與分機的誤判（議題 F34、F38），數字偏低。
- 「不計分」欄是 gold 標了 excluded 的 keypoint（議題 F39），不進任何分母。

## 每題

### Q1 cashier_contact（bm25_only） — ok（run01，204.9 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "claude", "context_quote": "總機電話：02-29393091 緊急事件通聯窗口", "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "g
- 現場讀取：live_changed×1、live_new×1、live_same×1、snapshot_fallback×2

### Q2 course_limit（bm25_only） — ok（run01，22.8 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verd
- disagreement：{"keypoint": "K7", "rule": "hit", "claude": "irrelevant", "claude_reason": "答案沒有提到第四學年下限 10 學分（context 裡的 10 學分是博士班上限，不是學士班下限）", "rule_detail": {"matched_expressions": ["10學分"]}}
- 現場讀取：live_changed×1、live_same×4

### Q3 leave_form_download（bm25_only） — ok（run01，33.6 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict": "irrelevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verd
- 現場讀取：live_changed×5

### Q4 resumption（bm25_only） — ok（run01，27.7 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.5833、Hallucination 0.0833；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×5

### Q5 leave_of_absence（bm25_only） — ok（run01，24.3 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.3261、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1、live_same×4

### Q6 leave_and_library_phone（bm25_only） — ok（run01，30.4 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.1321、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×2、live_same×3

### Q7 master_transfer（bm25_only） — ok（run01，21.8 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.7037、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 不計分：K10（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 不計分：K11（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 現場讀取：live_changed×3、live_same×2

### Q8 dorm_deposit（bm25_only） — ok（run01，62.9 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.6522、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×5

### Q9 master_double_major（bm25_only） — ok（run01，22.6 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.4783、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "claude", "context_quote": "紙本送達申請學系，逾期不予受理", "stated_correctly": false, "grounded": fal
- 現場讀取：live_changed×1、live_same×4

### Q10 overseas_exchange_credit（bm25_only） — ok（run01，66.5 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.5、Hallucination 0.0385；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1、live_same×4

### Q11 cross_school_double_major（bm25_only） — ok（run01，33.3 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.619、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×2、live_same×3

### Q1 cashier_contact（agent_tools） — ok（run01，21.8 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 1.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- disagreement：{"keypoint": "K2", "rule": "wrong", "claude": "relevant", "claude_reason": "答案給出分機 62120，與官網頁尾標示的分機一致，沒有出現其他分機", "rule_detail": {"matched_expressions": ["62120"], "wrong": {"disallowed": [], "unknown_values": ["160512"]}}}

### Q2 course_limit（agent_tools） — ok（run01，82.1 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.7143、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": false, "in_context_source": "claude", "context_quote": null, "stated_correctly": false, "grounded": false, "verdict
- 現場讀取：live_same×1

### Q3 leave_form_download（agent_tools） — ok（run01，29.5 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 1.0、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1

### Q4 resumption（agent_tools） — ok（run01，30.3 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.3889、Hallucination 0.0556；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q5 leave_of_absence（agent_tools） — ok（run01，31.8 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.25、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q6 leave_and_library_phone（agent_tools） — ok（run01，146.2 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.1765、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×2

### Q7 master_transfer（agent_tools） — ok（run01，25.9 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.7037、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 不計分：K10（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- 不計分：K11（F39，gold 沒說明「上學期／下學期」是申請所在的學期還是生效學期，答案兩種說法都可能；先不計分；判 irrelevant）
- disagreement：{"keypoint": "K28", "rule": "miss", "claude": "relevant", "claude_reason": "答案寫地點行政大樓四樓（辦理註冊組事務的地點）", "rule_detail": {}}
- 現場讀取：live_changed×1

### Q8 dorm_deposit（agent_tools） — ok（run01，21.6 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.6667、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q9 master_double_major（agent_tools） — ok（run01，26.5 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.5652、Hallucination 0.0；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×1

### Q10 overseas_exchange_credit（agent_tools） — ok（run01，39.2 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.5、Hallucination 0.0385；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_same×2

### Q11 cross_school_double_major（agent_tools） — ok（run01，22.4 秒）
- 第幾次：第 1 次（共 1 次）：run01 ok（用這個）
- 階段 3 已算分：Completeness 0.6667、Hallucination 0.0476；漏斗 [{"id": "K1", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict": "relevant"}, {"id": "K2", "in_context": true, "in_context_source": "inferred", "context_quote": null, "stated_correctly": true, "grounded": true, "verdict"
- 現場讀取：live_changed×1、live_same×1

## live 與轉址觀察（F19）

- 全批現場讀取狀態：live_changed×20、live_new×1、live_same×45、snapshot_fallback×2
- 走到轉址的頁面：沒有（預期：只有第 1 題與提到出納組的第 8 題可能走到總務處人員頁）
- 渲染（Chromium）次數沒有寫進 prediction；要看見它，請讀 `logs/Qxx.log`（已開 `LIVE_LOG=info`）。
