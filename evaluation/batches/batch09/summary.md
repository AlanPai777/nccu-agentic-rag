# batch09 階段 A 摘要

- 開始：2026-11-30T15:18:21+08:00；live：True；瀏覽器：True；單題上限：600 秒
- 模型：gemma4:31b-cloud；git：ea628e9

| 題 | 題目 | 狀態 | run | 耗時(秒) | 答案字數 | Accuracy(規則) | ROUGE-L F | Context 句子 P（字串比對，只供比較） |
|---|---|---|---|---|---|---|---|---|
| Q1 | cashier_contact | ok | run10 | 23.80 | 131 | 3/3 | 0.29 | 0.02 |
| Q2 | course_limit | ok | run03 | 51.10 | 374 | 3/5 | 0.26 | 0.00 |
| Q3 | leave_form_download | ok | run03 | 73.00 | 1797 | 2/2 | 0.10 | 0.00 |
| Q4 | resumption | ok | run03 | 112.40 | 1194 | 7/9 | 0.26 | 0.01 |
| Q5 | leave_of_absence | ok | run03 | 85.20 | 1478 | 11/16 | 0.19 | 0.03 |
| Q6 | leave_and_library_phone | ok | run03 | 234.40 | 1447 | 12/23 | 0.21 | 0.02 |
| Q7 | master_transfer | error | run04 | 33.10 | - | - | - | - |
| Q8 | dorm_deposit | ok | run04 | 65.90 | 1204 | 5/7 | 0.19 | 0.02 |
| Q9 | master_double_major | ok | run04 | 63.00 | 850 | 4/4 | 0.25 | 0.08 |
| Q10 | overseas_exchange_credit | ok | run03 | 63.10 | 949 | 3/9 | 0.24 | 0.02 |
| Q11 | cross_school_double_major | ok | run04 | 61.90 | 952 | 3/4 | 0.26 | 0.05 |
| Q1 | cashier_contact | ok | bm25_only/run03 | 216.40 | 109 | 0/3 | 0.03 | 0.00 |
| Q2 | course_limit | ok | bm25_only/run03 | 21.20 | 309 | 1/5 | 0.11 | 0.00 |
| Q3 | leave_form_download | ok | bm25_only/run03 | 34.80 | 573 | 0/2 | 0.10 | 0.00 |
| Q4 | resumption | ok | bm25_only/run03 | 28.00 | 1501 | 2/9 | 0.18 | 0.03 |
| Q5 | leave_of_absence | ok | bm25_only/run03 | 28.50 | 1434 | 2/16 | 0.11 | 0.02 |
| Q6 | leave_and_library_phone | ok | bm25_only/run03 | 32.80 | 828 | 1/23 | 0.10 | 0.00 |
| Q7 | master_transfer | ok | bm25_only/run03 | 24.70 | 1071 | 5/5 | 0.24 | 0.05 |
| Q8 | dorm_deposit | ok | bm25_only/run03 | 64.10 | 925 | 3/7 | 0.28 | 0.04 |
| Q9 | master_double_major | ok | bm25_only/run03 | 31.80 | 786 | 2/4 | 0.20 | 0.06 |
| Q10 | overseas_exchange_credit | ok | bm25_only/run03 | 66.20 | 379 | 2/9 | 0.31 | 0.02 |
| Q11 | cross_school_double_major | ok | bm25_only/run03 | 31.20 | 1220 | 4/4 | 0.18 | 0.01 |
| Q1 | cashier_contact | ok | agent_tools/run03 | 26.70 | 191 | 1/3 | 0.22 | 0.02 |
| Q2 | course_limit | ok | agent_tools/run03 | 73.60 | 534 | 3/5 | 0.35 | 0.01 |
| Q3 | leave_form_download | ok | agent_tools/run03 | 40.40 | 843 | 2/2 | 0.15 | 0.01 |
| Q4 | resumption | ok | agent_tools/run03 | 36.40 | 990 | 1/9 | 0.18 | 0.01 |
| Q5 | leave_of_absence | ok | agent_tools/run03 | 29.40 | 884 | 1/16 | 0.10 | 0.05 |
| Q6 | leave_and_library_phone | ok | agent_tools/run03 | 70.80 | 1137 | 6/23 | 0.12 | 0.01 |
| Q7 | master_transfer | ok | agent_tools/run03 | 24.40 | 1111 | 4/5 | 0.24 | 0.10 |
| Q8 | dorm_deposit | ok | agent_tools/run03 | 28.10 | 1068 | 3/7 | 0.27 | 0.12 |
| Q9 | master_double_major | ok | agent_tools/run03 | 33.40 | 781 | 2/4 | 0.25 | 0.14 |
| Q10 | overseas_exchange_credit | ok | agent_tools/run03 | 62.40 | 998 | 2/9 | 0.24 | 0.04 |
| Q11 | cross_school_double_major | ok | agent_tools/run03 | 29.70 | 827 | 3/4 | 0.29 | 0.04 |

指標版本 2026-11-29.all-keypoints：Context 句子 Recall 要等階段 3 由 Claude 判斷「有沒有讀到」才算（階段 A 之後只有字串比對的 Precision）；此版本之前的 Context 數字不能與之後的直接比較。

## 需要你看的

- Q7 master_transfer：error

下一步：停在這裡等使用者說「開始評測」並同意開子代理（階段 B，一題一題）。
