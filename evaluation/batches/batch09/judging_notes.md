# batch09 判斷備忘（judging_notes.md）

**這個檔案在做什麼**
- 記錄 batch09（第二輪；batch08 用新版 gold 重判的結果算第一輪）做 Keypoint 判斷時的取捨，讓三個系統與各題用同一把尺，也讓使用者能抽查。
- 記錄評測進度，中斷後好接續。

**這個檔案不是什麼**：不是規則，沒有程式讀它，不影響分數。

**沿用**：`judging-rules.md`（含「對照實驗新增的慣例」與「聯絡人與配對 keypoint」）、`batch07`／`batch08` 的 judging_notes。gold：提交 `ea628e9`（計分條目 307）。
系統版本 `ea628e9`（`rag/` 與 batch08 的 `ebe6f4c` 相同）。Q7 本系統第一次（run04）Ollama 連線失敗，重跑為 run05。
判斷者：Claude Code，依設計會看 gold，判斷時知道是哪個系統。隔離回推由子代理做（`isolated-v3`）。

**使用者決定（本批適用）**：聯絡人原條目至少一組正確算對、配對條目任一組錯判 wrong；子代理只因對自己的輸出檔用 `Edit` 違規時自動重做並記錄，其他違規停下來問；配對條目只讀到代表線算沒讀到。

## 進度
| 題 | B1 | B2 | B3 |
|---|---|---|---|
| Q1 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q2 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q3 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q4 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q5 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q6 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q7 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q8 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q9 | 完成（重做後稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q10 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q11 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |

## 取捨紀錄
（格式：題｜系統｜keypoint｜情況｜我的判法｜理由）
Q1｜B1｜K1｜讀到的是學務處頁尾的政大總機｜irrelevant、in_context true｜同 batch08
Q1｜B2｜K2｜規則版因房號 160512 判 wrong｜relevant｜已知類型（batch07、batch08 同）
Q2｜B1｜K5、K7｜只有博士班上限 10 學分｜irrelevant｜同 batch08（K7 規則版判 hit，照列）
Q2｜B3｜K4｜只寫超減修申請｜irrelevant、in_context false｜同 batch08
Q3｜B1｜K1、K2｜只給表單服務系統查詢頁｜irrelevant｜同 batch08
Q4｜B1、B2｜K4｜下載連結是 thinker 網站的 PDF｜wrong｜同 batch07／08
Q4｜B1｜K6｜委託附件寫身分證明影本｜wrong｜同 batch07／08
Q4｜B3｜K24｜期滿情境只寫辦妥繳費註冊｜irrelevant、in_context false（讀到的「即完成復學手續」是提早復學的）｜同 batch08
Q4｜B3｜K25～K27｜王組長 63273、盧翠婷 63010、薛健吾 67800 全部相符；教務長不列入｜relevant｜本批沒有配錯
Q4｜B3｜K15、K17｜規則版判 wrong（分機黏號 F34）｜relevant｜已知類型
Q5｜B1、B2｜K11、K15｜攜帶學生證、先經所屬學系同意｜relevant｜同 batch07／08
Q5｜B1｜K46｜只寫新生免繳｜irrelevant｜較窄的規則
Q5｜B3｜K30｜只寫領取方式「親領」，沒寫三個工作天後到註冊組承辦人處｜irrelevant、in_context true｜**邊界，請抽查**（比照 K34 只寫比例判沒提）
Q5｜B3｜K31、K32｜領取方式寫郵寄、iNCCU 查詢｜relevant｜主要資訊一致（同 batch08 的 K32）
Q5｜B3｜K51、K53、K55、K57｜規則版 wrong（F34）｜relevant｜已知類型
Q5｜三系統｜K61～K66｜沒有配錯｜—｜本系統列的承辦人全部相符
Q6｜B2｜K62、K67｜場地借用段落給典閱組分機 63180、達賢圖 82377057；規則版判 wrong｜irrelevant（使用者 2026-11-30 決定 A）｜號碼、單位、用途都和來源一致，是同一單位的另一條線，不是 keypoint 要的那條；規則版不一致照列。之後同類情況照此判
Q6｜B1｜K16、K22｜讀到的是教師研習中心表單｜irrelevant、in_context false｜同 batch08
Q6｜B2｜K63／K67｜主線寫 02-29393091 判 relevant；K67 見上｜｜同 batch08
Q6｜B3｜K61～K67｜把圖書資訊學研究所分機 62952 寫成圖書館電話｜K63 relevant（總機一致），其餘 irrelevant｜同 batch08；**請抽查**：聯絡人的新判法把「號碼歸錯單位」判 wrong，這幾條是圖書館線路條目，仍沿用 batch08；若改判 wrong 影響 Hallucination
Q6｜B3｜K68～K73｜六個單位的承辦人全部相符｜relevant｜沒有配錯
Q6｜B3｜K49、K51、K53、K57｜規則版 wrong（F34）｜relevant｜已知類型
Q7｜B1、B2｜K18｜沒寫轉所在新學期生效｜irrelevant｜同 batch08
Q7｜B1、B2｜K25（與 B1 K28、B2 K26、K28）｜網址或樓層主張回推判沒依據｜relevant、答對但沒依據｜同 batch08
Q7｜B2、B3｜K28｜規則版 miss（F38）｜relevant｜已知類型
Q7｜B3｜K26｜提到學分認定申請書沒附連結｜irrelevant｜同 batch08
Q7｜三系統｜K30｜B1 蔡侑町 63278、B3 王組長 63273 與鄧編審 63277 皆相符；B2 只給代表線｜｜本題沒有配錯
Q8｜B1、B2｜K21｜只給政大總機｜irrelevant｜同 batch07／08
Q8｜B1、B2｜K18｜表單名稱多一個「退」字｜relevant｜同前批
Q8｜B3｜K24、K25｜住宿組與出納組承辦人全部相符｜relevant｜沒有配錯
Q9｜B2｜K9｜沒寫不符資格取消錄取｜irrelevant｜同前批
Q9｜B3｜K22～K24｜王組長 63273、鄧編審 63277 相符｜relevant｜沒有配錯
Q10｜三系統｜K15｜流程少教務長核定｜wrong｜同 batch07／08
Q10｜B3｜K22、K28｜通識中心只給分機 67874（登記代表線）｜K22 relevant、K28 irrelevant｜沒有配錯
Q10｜B3｜K20（規則 wrong）｜分機 63277 後接清單編號 3 被黏成 632773｜判斷 relevant｜已知類型（F34）
Q10｜B3｜K21（規則 miss）｜樓層寫在單位名稱的下一行｜判斷 relevant｜已知類型（F38）
Q11｜B1｜K5～K7、K9～K11、K15｜答案內容來自系統讀到的臺北藝術大學輔系頁面，系統沒有讀到台聯大的流程｜keypoint 判 relevant，in_context false｜同 batch07 的觀察（答對但沒依據）
Q11｜B2｜K11｜流程少加修學校註冊組｜wrong｜同 batch07
Q11｜B1、B2｜K22｜只給註冊組代表線 63279｜K20 relevant、K22 irrelevant
Q11｜B3｜K22｜王組長 63273、鄧編審 63277 相符｜relevant｜沒有配錯
Q11｜B2、B3｜K21（規則 miss）｜樓層寫在單位名稱的下一行｜判斷 relevant｜已知類型（F38）
Q4｜B1｜K5（in_context）｜收尾比對發現讀到「親自申請者…請出示身分證明文件正本」｜改為 true｜同 batch08
Q6｜B1｜K50（in_context）｜收尾比對發現讀到教務處頁尾「行政大樓四樓」｜改為 true｜同 batch07／08 的頁尾慣例
Q6｜B1 K22、B2 K46（in_context）｜讀到的是教師研習中心表單、只講新生與轉學生的流程｜維持 false｜batch07 曾判 true，**請抽查**
Q6｜三系統｜K74、K75（取代 K61–K67，使用者 2026-11-30 決定）｜B1 沒給電話：兩條沒提；B2 列總圖等一般電話與服務專線，逐支對照當時讀到的圖書館官網頁面相符：兩條對；B3 只給圖資所 62952：K74 沒提、K75 錯｜｜第一輪同樣處理（batch08/judge_supplement.json）

## 回推重做紀錄
- Q9 B1：只對自己的輸出檔用 `Edit`（2 次），稽核 FAIL，該次結果不採用，依使用者決定自動重做（2026-11-30）。
