# batch08 判斷備忘（judging_notes.md）

**這個檔案在做什麼**
- 記錄 batch08（B1、B2、B3 同一版本 `ebe6f4c` 各跑一次）做 Keypoint 判斷時的取捨，讓三個系統與各題用同一把尺，也讓使用者能抽查。
- 記錄評測進度，中斷後好接續。

**這個檔案不是什麼**
- 不是規則：不改變 `judging-rules.md`，沒有程式讀它，不影響分數。

**沿用**：`judging-rules.md`（含「對照實驗新增的慣例」）與 `batch07/judging_notes.md` 的做法；指標版本 `2026-11-29.all-keypoints`（`not_applicable` 算沒提到，也判 in_context）。
判斷者：Claude Code 本 session，依設計會看 gold，判斷時知道是哪個系統。隔離回推由子代理做（`isolated-v3`），同一題的 B1、B2 同時開，B3 另開。

## 進度
| 題 | B1 | B2 | B3 |
|---|---|---|---|
| Q1 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q2 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q3 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（重做後稽核 PASS） |
| Q4 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q5 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q6 | 完成（稽核 PASS） | 完成（重做後稽核 PASS） | 完成（稽核 PASS） |
| Q7 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q8 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q9 | 完成（重做後稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q10 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |
| Q11 | 完成（稽核 PASS） | 完成（稽核 PASS） | 完成（稽核 PASS） |

## 取捨紀錄
（格式：題｜系統｜keypoint｜情況｜我的判法｜理由）
Q1｜B2｜K2｜規則版因房號 160512 判 wrong，判斷為 relevant｜不一致照列，兩邊都不調整｜與 batch07 同一情況（F34 類的已知誤判）
Q2｜B1｜K5｜答案只給法律系博士班上限 10 學分｜irrelevant｜與 batch07 同判：單一系所的規定不等於陳述「各系所自定」
Q2｜B1｜K7｜規則版因「10學分」判 hit（其實是博士班上限）｜irrelevant｜與 batch07 同一型不一致，照列
Q2｜B3｜K4｜答案只寫超過上限者要提出超減修申請，沒寫系主任核可與至多 6 學分｜irrelevant、in_context false｜keypoint 的主要資訊是核可與上限；讀到的「六學分為限」是校際選課
Q3｜B1｜K2｜答案明說沒有直接下載連結，只給表單服務系統查詢頁 query.jsp｜irrelevant｜與 batch07 同判
Q3｜B2｜K1、K2｜答案列表單服務系統（無連結）與歷史系、台文所的表單頁，標明是系所專屬；沒有宣稱它們是教務處的休學申請書連結，也沒寫編號｜irrelevant（不判 wrong）｜比照 batch07「沒有宣稱是該表單就判沒提」；**邊界情況，請抽查**（若視為給了不同的下載連結，K2 應為 wrong，只影響 Hallucination，Completeness 不變）
Q3｜B3｜（流程）｜第一個回推子代理對自己的輸出檔用了 4 次 Edit，稽核 FAIL｜該次結果不採用、不複製進 run 資料夾；使用者決定重做（2026-11-29），提示詞不變｜依「只准 Read 輸入、Write 輸出」
Q4｜B1、B2｜K3、K4｜表單名稱沒有編號且連結不帶編號 → K3 irrelevant（in_context true）；連結是別的網址 → K4 wrong｜如左｜與 batch07 同判
Q4｜B1｜K5、K6、K7｜答案只寫非本人親辦附委託人與代辦人身分證影本｜K5 irrelevant（沒寫本人親辦）、K6 wrong（影本，使用者 batch07 確認）、K7 irrelevant（提到委託書沒附連結）｜沿用慣例
Q4｜B3｜K5｜把「帶學生證或身分證正本」寫在非本人親辦之下｜irrelevant（沒有寫本人親辦要帶；沒有明寫相反）｜同上
Q4｜B3｜K24｜期滿情境只寫繳費註冊，另外要求到註冊組辦理｜irrelevant｜先前判 relevant 的答案都寫了繳費即完成（或「即可」）；這份沒有表示完成，還加了一步

Q4｜B3｜K17、K18、K20｜規則版判 wrong／miss（分機黏號 F34、樓層要和單位名稱同一行 F38）｜判 relevant｜已知類型，不一致照列

Q5｜B1、B2｜K11｜答案只寫攜帶學生證（查驗後發還）｜relevant｜與 batch07 同判
Q5｜B1｜K15｜答案寫「先經所屬學系所同意」｜relevant｜與 batch07 同判；B2 只寫「相關會簽單位」判 irrelevant
Q5｜B1｜K50｜答案寫辦理地點行政大樓四樓，回推判沒依據｜relevant（in_context true，頁尾）｜與 batch07 Q7 K28 同做法；規則版 miss（F38）
Q5｜B3｜K27、K28｜答案省略「居留事由為就讀」的條件｜relevant（回推判沒依據）｜主要資訊一致
Q5｜B3｜K32｜iNCCU 查詢寫在證明書領取方式裡，沒寫「不需證明書」｜relevant｜主要資訊一致；回推子代理也提到不確定
Q5｜B3｜K34、K35｜只寫依基準日按比例退費｜irrelevant｜沒有退幾成與區間
Q5｜B3｜K49、K51、K53、K57｜規則版 wrong（F34 黏號）｜relevant｜已知類型

Q6｜B2｜（流程）｜回推子代理對自己的輸出檔用了 2 次 Edit，稽核 FAIL｜該次結果不採用、不複製進 run 資料夾；使用者決定重做（2026-11-29）

Q6｜B1｜K22｜讀到的「擬准予休學」出自教師研習中心的退學申請單，不是教務處註冊組｜irrelevant、in_context false｜事實要歸在對的單位；**batch07 同題 B1 判讀到，本批不同**，只影響 Sentence Recall 一條
Q6｜B1｜K16｜圖書館確認還書只寫給教師研習中心學員｜irrelevant、in_context false｜不是一般休學的圖書館會簽
Q6｜B3｜K61～K67｜答案把圖書資訊學研究所的電話（分機 62952）寫成圖書館聯絡電話｜K63 relevant（號碼 (02)2939-3091 與政大總機一致，沿用先例），其餘 irrelevant（沒有給該條線）｜沿用「給別組聯絡方式判沒提」與「總機寫成圖書館總機判 relevant」兩個先例；**答錯單位這件事沒有指標反映（回推判有依據），findings 要列出，請抽查**
Q6｜B3｜K11｜身分證件寫在非本人親辦之下｜irrelevant｜同 Q4 K5
Q6｜B3｜K51、K53、K55｜規則版 wrong（F34 黏號）｜relevant｜已知類型

Q6｜B2｜K16｜讀到的是研究生離校程序的「至總圖或分館借還書櫃台辦理」，不是休學會簽｜irrelevant、in_context false｜事實要歸在對的情境
Q6｜B2｜K67｜給達賢圖四樓服務櫃檯 82377057｜irrelevant（另一條線）｜比照給別組聯絡；規則版 miss，一致
Q6｜B2｜K46｜只寫新生免繳｜irrelevant｜沿用慣例

Q7｜B1、B2｜K10、K11（excluded）｜只寫兩段期間沒對應上下學期｜irrelevant（B1 兩條 in_context true，B2 K10 true、K11 false）｜同 batch07
Q7｜B1｜K17｜只寫「核准後辦理休學…不得再申請」｜irrelevant（in_context true）｜不是「核准後不得更改或轉回原所」
Q7｜B1｜K28｜樓層回推判沒有依據（教務處頁尾）｜relevant、答對但沒依據｜同 batch07
Q7｜B2｜K28｜規則版 miss（F38），回推這次判有依據｜relevant｜已知類型

Q7｜B3｜K26｜提到學分認定申請書但沒附連結｜irrelevant（in_context false）｜條件成立卻沒寫
Q7｜B3｜K25｜步驟一給標準 moltke 連結，文末「來源」另把某系所網站的 PDF 標成申請書｜relevant｜表單連結給的是標準連結；文末是來源清單
Q7｜B3｜K27｜「鄧編審（分機 63277 或 63275）」，63275 是另一位職員｜relevant｜有正確配對（配錯清單已列）

Q8｜B1、B2｜K21｜只給政大總機｜irrelevant｜同 batch07
Q8｜B1、B2｜K18｜表單名稱多一個「退」字，編號在連結網址｜relevant｜同 batch07
Q8｜B1｜K19｜網址主張回推判沒有依據（網址不在 sources）｜relevant、答對但沒依據｜同 Q7 以前的網址處理
Q8｜B3｜K2、K3、K5、K15｜沒寫服務台簽章／退宿註記／到相關系所，主要事實一致｜relevant｜同 batch06 B3 先例

Q9｜B3｜K23｜規則版 miss（F38）｜relevant｜已知類型

Q10｜B1、B3｜K15（順序題）｜流程少教務長核定｜wrong｜同 batch07
Q10｜B2｜K13、K15｜寫了「教務處註冊組核辦→經教務長核定→登錄」｜relevant｜「核辦」視同複查，順序完整
Q10｜B1｜K12｜「由教務處核定後登錄」，沒寫註冊組｜relevant｜同 batch07
Q10｜B2｜K16｜寫申請人先送對應單位｜irrelevant｜同 batch07
Q10｜B3｜K22｜只給通識中心單位分機 67874｜irrelevant（in_context true）｜只有人員才算
Q10｜B3｜K23｜4 樓寫在註冊組底下｜irrelevant（in_context true：通識中心人員頁頁尾有行政大樓四樓）｜答案沒有把樓層給通識中心（batch06 B3 的答案有，判 relevant）

Q11｜B1｜K5～K11、K13｜流程與規定出自臺北藝術大學輔系申請表，內容與 gold 相同；回推判沒有依據｜relevant、in_context false（答對但沒依據）｜同 batch07
Q11｜B1｜K13｜明寫兩端註冊組由承辦人與組長簽核｜relevant（batch07 的答案沒寫）｜答案內容不同
Q11｜B1｜K16、K17｜只寫輔系的放棄與上限｜irrelevant｜同 batch07
Q11｜B1、B2、B3｜K21｜規則版 miss（F38），判 relevant｜已知類型
Q11｜B2｜（流程）｜c12 的 answer_span 比答案少一個字，程式不計這個主張（警告，非 FAIL）；不改子代理的輸出｜c12 原判 supported、沒有連到任何 keypoint，只讓主張數 23 變 22

Q6｜B2｜K46（in_context）｜讀到的只有新生／轉學生免繳｜in_context false；**batch07 同題 B2 判讀到，本批不同**，只影響 Sentence Recall 一條
Q7｜B3｜K27（連結）｜c21 含配錯的分機，依配錯判法不連到 keypoint（先前連了，2026-11-29 彙整時更正並重算）｜K27 只連 c20
Q9｜B1、B2、B3｜K19（in_context）｜先前判沒讀到是錯的：搜尋詞寫「自動放棄」，原文是「自願放棄」｜更正為讀到（彙整時以前幾批的引文回頭比對發現），已重算
Q10｜B1、B3｜K15（in_context）｜讀到的順序缺教務長｜in_context false（batch06 B3 判 true、batch07 B1 判 false，前例不一致）

### 稽核違規的處理（使用者決定，2026-11-29，只適用 batch08）
- 子代理只因「對自己的輸出檔用 Edit」違規時，自動重做一次（新資料夾、新子代理、提示詞不變），不用先問。
- 重做後仍違規，或出現任何別型違規（讀別的檔案、搜尋、shell 等），停下來問。
- 每次都記在這裡，findings 列出次數。目前：Q3 B3 一次、Q6 B2 一次、Q9 B1 一次（只對自己的輸出檔用 Edit，依決定自動重做）。

### 回頭比對（2026-11-29，全部評完後）
用前幾批判「有讀到」的引文比對本批 33 個 run 所有 `in_context=false` 的判斷：只找到上面 Q9 K19 一類的錯誤；其餘命中是刻意的判法（Q6 K22、K46，Q10 K15、K23，Q11 B1 的北藝大表）。這個比對抓不到從來沒有任何一批判讀到的事實。

### in_context 搜尋方法（2026-11-29，判 Q5 時發現）
先前用原始文字做關鍵詞搜尋，網頁文字被換行拆開時會漏。改為去掉空白與表格線後搜尋（和程式驗證引文的比法相同）。已回頭重查本批 Q1～Q4 與 batch07 補判的 70 筆，結果都不變。

### 聯絡人配錯的判法（使用者決定，2026-11-29，**只適用 batch08**；之後的批次要再問一次）
- 情況：只要求「任何一位」的聯絡人 keypoint，答案裡同一單位有正確的配對，也有確實配錯的配對。
- 判法：至少一組姓名（或職稱）與分機正確 → relevant；給的全部配錯 → wrong。三個系統一致。
- 配錯的主張不連到任何 keypoint（Claim P 會反映）；Evidence Support 照回推結果。
- 規則版因配錯或黏號誤判（F34）判 wrong 的不一致照列。
- 每個真的配錯記在下表，findings 單獨列出。gold 沒有 keypoint 檢查配對，列為 gold 的待決定事項；本批不改 gold。

| 題 | 系統 | 配錯內容 | 原因 |
|---|---|---|---|
| Q4 | B3 | 「陳助教 分機 63289」（63289 是黃盈儒；陳潔助教是 63288） | 系統的聯絡清單把多個分機掛在「陳助教」名下 |
| Q7 | B3 | 「鄧編審（分機 63277 或 63275）」（63275 是陳昀含；鄧懿賢是 63277；依索引中的註冊組頁面） | 同上，聯絡清單把兩個分機掛在「鄧編審」名下 |

## 用新版 gold 重判（2026-11-30，`judge_supplement.json`，結果在 `rescored_pairing_gold/`）
只補判 24 條配對 keypoint（三個系統共 72 筆）與一條改判；其他判定照舊。判法見 judging-rules「聯絡人與配對 keypoint」。
- 改判：Q10｜B3｜K22｜「通識中心分機 67874」現在是登記的代表線｜irrelevant → relevant。
- 配錯：Q4｜B3｜K25｜陳助教 63289（名冊是黃盈儒）；Q7｜B3｜K30｜鄧編審 63277 或 63275（63275 是陳昀含）。兩筆都判 wrong，配錯的主張連到配對條目。
- 舊資料、名冊查無、非代表線的個人分機：沒有遇到。
- **這次新定的慣例（使用者 2026-11-30 確認）**：配對 keypoint 的「有沒有讀到」＝系統讀到的文字裡有該單位任一位現任人員的姓名緊接其分機（只讀到代表線不算）。只影響 Sentence Recall。
- B1、B2 只有在 Q7 列了一位承辦人（蔡侑町 63278，正確）。
- 2026-11-30：24 條配對 keypoint 的文字改成「答案有列出……而且列出的每一組都正確。列幾位都可以……」（原「配對全部正確」可能誤讀成要列出所有人）。意思與判法不變；`rescored_pairing_gold/` 的複本保留舊文字。
