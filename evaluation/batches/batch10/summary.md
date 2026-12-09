# batch10 階段 A 摘要

- 開始：2026-11-30T21:48:48+08:00；live：True；瀏覽器：True；單題上限：600 秒
- 模型：gemma4:31b-cloud；git：1faf1bc

| 題 | 題目 | 狀態 | run | 耗時(秒) | 答案字數 | Accuracy(規則) | ROUGE-L F | Context 句子 P（字串比對，只供比較） |
|---|---|---|---|---|---|---|---|---|
| Q1 | cashier_contact | ok | run14 | 18.10 | 153 | 3/3 | 0.25 | 0.02 |
| Q2 | course_limit | ok | run04 | 35.90 | 791 | 2/5 | 0.32 | 0.01 |
| Q3 | leave_form_download | ok | run04 | 60.10 | 1898 | 2/2 | 0.10 | 0.00 |
| Q4 | resumption | ok | run04 | 91.10 | 1123 | 7/9 | 0.29 | 0.01 |
| Q5 | leave_of_absence | ok | run04 | 90.90 | 1868 | 12/16 | 0.20 | 0.03 |
| Q6 | leave_and_library_phone | ok | run04 | 163.40 | 1382 | 13/17 | 0.28 | 0.02 |
| Q7 | master_transfer | ok | run06 | 43.50 | 913 | 4/5 | 0.33 | 0.08 |
| Q8 | dorm_deposit | ok | run05 | 56.90 | 1040 | 4/7 | 0.23 | 0.02 |
| Q9 | master_double_major | ok | run05 | 60.80 | 814 | 4/4 | 0.25 | 0.08 |
| Q10 | overseas_exchange_credit | ok | run04 | 59.40 | 903 | 5/9 | 0.29 | 0.02 |
| Q11 | cross_school_double_major | ok | run05 | 66.30 | 919 | 3/4 | 0.29 | 0.05 |
| Q1 | cashier_contact | ok | bm25_only/run04 | 212.90 | 151 | 0/3 | 0.02 | 0.00 |
| Q2 | course_limit | ok | bm25_only/run04 | 16.50 | 208 | 1/5 | 0.13 | 0.00 |
| Q3 | leave_form_download | ok | bm25_only/run04 | 17.70 | 592 | 0/2 | 0.11 | 0.00 |
| Q4 | resumption | ok | bm25_only/run04 | 15.20 | 1600 | 2/9 | 0.18 | 0.03 |
| Q5 | leave_of_absence | ok | bm25_only/run04 | 16.90 | 1478 | 2/16 | 0.11 | 0.02 |
| Q6 | leave_and_library_phone | ok | bm25_only/run04 | 24.80 | 920 | 2/17 | 0.10 | 0.00 |
| Q7 | master_transfer | ok | bm25_only/run04 | 17.00 | 993 | 4/5 | 0.31 | 0.05 |
| Q8 | dorm_deposit | ok | bm25_only/run04 | 53.70 | 1045 | 3/7 | 0.25 | 0.04 |
| Q9 | master_double_major | ok | bm25_only/run04 | 17.50 | 882 | 2/4 | 0.22 | 0.06 |
| Q10 | overseas_exchange_credit | ok | bm25_only/run04 | 84.50 | 856 | 2/9 | 0.25 | 0.02 |
| Q11 | cross_school_double_major | ok | bm25_only/run04 | 25.40 | 736 | 4/4 | 0.28 | 0.01 |
| Q1 | cashier_contact | ok | agent_tools/run04 | 13.50 | 133 | 1/3 | 0.28 | 0.02 |
| Q2 | course_limit | ok | agent_tools/run04 | 59.10 | 757 | 3/5 | 0.27 | 0.01 |
| Q3 | leave_form_download | ok | agent_tools/run04 | 21.90 | 615 | 2/2 | 0.17 | 0.01 |
| Q4 | resumption | ok | agent_tools/run04 | 23.60 | 1178 | 4/9 | 0.26 | 0.07 |
| Q5 | leave_of_absence | ok | agent_tools/run04 | 19.00 | 853 | 1/16 | 0.12 | 0.05 |
| Q6 | leave_and_library_phone | ok | agent_tools/run04 | 37.80 | 882 | 2/17 | 0.12 | 0.01 |
| Q7 | master_transfer | ok | agent_tools/run04 | 17.80 | 1078 | 4/5 | 0.24 | 0.10 |
| Q8 | dorm_deposit | ok | agent_tools/run04 | 21.20 | 943 | 3/7 | 0.27 | 0.12 |
| Q9 | master_double_major | ok | agent_tools/run04 | 28.20 | 726 | 2/4 | 0.27 | 0.14 |
| Q10 | overseas_exchange_credit | ok | agent_tools/run04 | 70.90 | 1299 | 2/9 | 0.19 | 0.02 |
| Q11 | cross_school_double_major | ok | agent_tools/run04 | 23.20 | 826 | 3/4 | 0.25 | 0.08 |

指標版本 2026-11-29.all-keypoints：Context 句子 Recall 要等階段 3 由 Claude 判斷「有沒有讀到」才算（階段 A 之後只有字串比對的 Precision）；此版本之前的 Context 數字不能與之後的直接比較。

下一步：停在這裡等使用者說「開始評測」並同意開子代理（階段 B，一題一題）。
