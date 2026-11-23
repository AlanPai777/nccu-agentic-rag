# batch07 階段 A 摘要

- 開始：2026-11-23T21:05:38+08:00；live：True；瀏覽器：True；單題上限：600 秒
- 模型：gemma4:31b-cloud；git：1796a95（evaluation/ 有未提交修改）

| 題 | 題目 | 狀態 | run | 耗時(秒) | 答案字數 | Accuracy(規則) | ROUGE-L F | Context 句子 P（字串比對，只供比較） |
|---|---|---|---|---|---|---|---|---|
| Q1 | cashier_contact | ok | bm25_only/run01 | 204.90 | 73 | 0/2 | 0.11 | 0.00 |
| Q2 | course_limit | ok | bm25_only/run01 | 22.80 | 141 | 1/5 | 0.18 | 0.00 |
| Q3 | leave_form_download | ok | bm25_only/run01 | 33.60 | 562 | 0/2 | 0.15 | 0.00 |
| Q4 | resumption | ok | bm25_only/run01 | 27.70 | 1658 | 2/9 | 0.18 | 0.04 |
| Q5 | leave_of_absence | ok | bm25_only/run01 | 24.30 | 1125 | 2/7 | 0.12 | 0.02 |
| Q6 | leave_and_library_phone | ok | bm25_only/run01 | 30.40 | 980 | 1/14 | 0.11 | 0.00 |
| Q7 | master_transfer | ok | bm25_only/run01 | 21.80 | 990 | 5/5 | 0.26 | 0.06 |
| Q8 | dorm_deposit | ok | bm25_only/run01 | 62.90 | 1222 | 3/7 | 0.24 | 0.04 |
| Q9 | master_double_major | ok | bm25_only/run01 | 22.60 | 530 | 2/4 | 0.27 | 0.07 |
| Q10 | overseas_exchange_credit | ok | bm25_only/run01 | 66.50 | 789 | 2/9 | 0.27 | 0.04 |
| Q11 | cross_school_double_major | ok | bm25_only/run01 | 33.30 | 1142 | 4/4 | 0.20 | 0.01 |
| Q1 | cashier_contact | ok | agent_tools/run01 | 21.80 | 139 | 1/2 | 0.27 | 0.04 |
| Q2 | course_limit | ok | agent_tools/run01 | 82.10 | 342 | 3/5 | 0.42 | 0.01 |
| Q3 | leave_form_download | ok | agent_tools/run01 | 29.50 | 706 | 2/2 | 0.22 | 0.01 |
| Q4 | resumption | ok | agent_tools/run01 | 30.30 | 974 | 1/4 | 0.18 | 0.01 |
| Q5 | leave_of_absence | ok | agent_tools/run01 | 31.80 | 944 | 1/5 | 0.15 | 0.05 |
| Q6 | leave_and_library_phone | ok | agent_tools/run01 | 146.20 | 864 | 2/12 | 0.15 | 0.01 |
| Q7 | master_transfer | ok | agent_tools/run01 | 25.90 | 1092 | 4/5 | 0.25 | 0.12 |
| Q8 | dorm_deposit | ok | agent_tools/run01 | 21.60 | 1004 | 3/5 | 0.27 | 0.14 |
| Q9 | master_double_major | ok | agent_tools/run01 | 26.50 | 786 | 2/4 | 0.28 | 0.16 |
| Q10 | overseas_exchange_credit | ok | agent_tools/run01 | 39.20 | 865 | 2/9 | 0.26 | 0.06 |
| Q11 | cross_school_double_major | ok | agent_tools/run01 | 22.40 | 977 | 4/4 | 0.22 | 0.05 |

指標版本 2026-11-15.excluded-keypoints：Context 句子 Recall 要等階段 3 由 Claude 判斷「有沒有讀到」才算（階段 A 之後只有字串比對的 Precision）；此版本之前的 Context 數字不能與之後的直接比較。

下一步：停在這裡等使用者說「開始評測」並同意開子代理（階段 B，一題一題）。
