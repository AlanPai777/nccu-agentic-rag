# batch08 階段 A 摘要

- 開始：2026-11-29T20:18:28+08:00；live：True；瀏覽器：True；單題上限：600 秒
- 模型：gemma4:31b-cloud；git：ebe6f4c

| 題 | 題目 | 狀態 | run | 耗時(秒) | 答案字數 | Accuracy(規則) | ROUGE-L F | Context 句子 P（字串比對，只供比較） |
|---|---|---|---|---|---|---|---|---|
| Q1 | cashier_contact | ok | run08 | 22.70 | 153 | 3/3 | 0.26 | 0.02 |
| Q2 | course_limit | ok | run02 | 64.90 | 329 | 3/5 | 0.24 | 0.00 |
| Q3 | leave_form_download | ok | run02 | 70.70 | 1733 | 2/2 | 0.11 | 0.00 |
| Q4 | resumption | ok | run02 | 94.50 | 1251 | 5/9 | 0.29 | 0.01 |
| Q5 | leave_of_absence | ok | run02 | 85.80 | 1397 | 12/16 | 0.25 | 0.03 |
| Q6 | leave_and_library_phone | ok | run02 | 152.60 | 1494 | 11/23 | 0.23 | 0.03 |
| Q7 | master_transfer | ok | run03 | 58.80 | 942 | 4/5 | 0.26 | 0.08 |
| Q8 | dorm_deposit | ok | run03 | 65.80 | 983 | 6/7 | 0.26 | 0.02 |
| Q9 | master_double_major | ok | run03 | 52.20 | 811 | 3/4 | 0.24 | 0.08 |
| Q10 | overseas_exchange_credit | ok | run02 | 73.00 | 983 | 4/9 | 0.21 | 0.02 |
| Q11 | cross_school_double_major | ok | run03 | 67.50 | 911 | 3/4 | 0.26 | 0.05 |
| Q1 | cashier_contact | ok | bm25_only/run02 | 217.40 | 134 | 0/3 | 0.03 | 0.00 |
| Q2 | course_limit | ok | bm25_only/run02 | 22.30 | 309 | 1/5 | 0.10 | 0.00 |
| Q3 | leave_form_download | ok | bm25_only/run02 | 28.50 | 488 | 0/2 | 0.13 | 0.00 |
| Q4 | resumption | ok | bm25_only/run02 | 22.50 | 1734 | 2/9 | 0.15 | 0.03 |
| Q5 | leave_of_absence | ok | bm25_only/run02 | 24.00 | 1623 | 1/16 | 0.10 | 0.02 |
| Q6 | leave_and_library_phone | ok | bm25_only/run02 | 44.50 | 1339 | 2/23 | 0.09 | 0.00 |
| Q7 | master_transfer | ok | bm25_only/run02 | 34.10 | 897 | 5/5 | 0.27 | 0.05 |
| Q8 | dorm_deposit | ok | bm25_only/run02 | 69.20 | 1083 | 3/7 | 0.25 | 0.04 |
| Q9 | master_double_major | ok | bm25_only/run02 | 27.10 | 953 | 2/4 | 0.25 | 0.06 |
| Q10 | overseas_exchange_credit | ok | bm25_only/run02 | 61.90 | 726 | 2/9 | 0.23 | 0.02 |
| Q11 | cross_school_double_major | ok | bm25_only/run02 | 27.20 | 816 | 3/4 | 0.23 | 0.01 |
| Q1 | cashier_contact | ok | agent_tools/run02 | 31.10 | 139 | 1/3 | 0.28 | 0.02 |
| Q2 | course_limit | ok | agent_tools/run02 | 91.00 | 596 | 0/5 | 0.12 | 0.00 |
| Q3 | leave_form_download | ok | agent_tools/run02 | 63.90 | 1041 | 0/2 | 0.07 | 0.00 |
| Q4 | resumption | ok | agent_tools/run02 | 26.60 | 734 | 1/9 | 0.16 | 0.01 |
| Q5 | leave_of_absence | ok | agent_tools/run02 | 32.10 | 718 | 1/16 | 0.12 | 0.05 |
| Q6 | leave_and_library_phone | ok | agent_tools/run02 | 92.50 | 1351 | 6/23 | 0.13 | 0.01 |
| Q7 | master_transfer | ok | agent_tools/run02 | 31.20 | 1104 | 4/5 | 0.24 | 0.10 |
| Q8 | dorm_deposit | ok | agent_tools/run02 | 27.70 | 1131 | 3/7 | 0.25 | 0.12 |
| Q9 | master_double_major | ok | agent_tools/run02 | 32.50 | 827 | 2/4 | 0.23 | 0.14 |
| Q10 | overseas_exchange_credit | ok | agent_tools/run02 | 37.90 | 1026 | 2/9 | 0.23 | 0.04 |
| Q11 | cross_school_double_major | ok | agent_tools/run02 | 27.80 | 1003 | 3/4 | 0.23 | 0.08 |

指標版本 2026-11-29.all-keypoints：Context 句子 Recall 要等階段 3 由 Claude 判斷「有沒有讀到」才算（階段 A 之後只有字串比對的 Precision）；此版本之前的 Context 數字不能與之後的直接比較。

下一步：停在這裡等使用者說「開始評測」並同意開子代理（階段 B，一題一題）。
