; 在 AutoCAD 裡用的小工具。這一份是給人改的原稿；繪圖員載入的是最外面的 cad-agent.lsp，改完這裡跑 python cad.py acad --build 重做。
; 只讀寫圖旁邊的兩個小檔：圖名.agent（agent 寫的清單）、圖名.picked（他選了什麼、說了什麼）。不連線、不開別的程式、不執行清單裡的東西。
; 只用基本的 AutoLISP（LT 2024 以後的 Windows 版也有），不用 ActiveX；只有多重引線的字先試 ActiveX，不行再用基本的。
; 每改一處都先核對圖上還是清單寫的舊樣子，改完再讀一次，沒改成就說沒改成。

(vl-catch-all-apply 'vl-load-com)

; ---- 字：檔案裡只放英數，%4E2D 是一個中文字。2021 以前的版本不收中文字碼，改用 Big5 ----
(setq cga:uni (equal 20013 (vl-catch-all-apply (function (lambda () (ascii (chr 20013)))))))

(defun cga:hex (h / n i c)
  (setq n 0 i 1)
  (repeat 4
    (setq c (ascii (substr h i 1)) i (1+ i)
          n (+ (* n 16) (if (> c 64) (- c 55) (- c 48)))))
  n)

; ("%" 第幾個 幾段)：太長的字切段另外放。少一段就給 nil，寧可說沒改成，也不要寫一半進去
(defun cga:s (s / out i c h)
  (if (= 'LIST (type s))
    (if (= (length (setq h (cdr (assoc (cadr s) cga:long)))) (caddr s)) (apply 'strcat (mapcar 'cga:s h)))
    (progn
      (setq out "" i 1)
      (while (/= "" (setq c (substr s i 1)))
        (if (= c "%")
          (setq h (substr s (1+ i) 4)
                i (+ i 5)
                out (strcat out
                      (cond (cga:uni (chr (cga:hex h)))
                            ((< (cga:hex h) 128) (chr (cga:hex h)))
                            ((cdr (assoc h cga:tab)))
                            ((cdr (assoc h cga:big5)))
                            ("?"))))
          (setq out (strcat out c) i (1+ i))))
      out)))

; 反過來：寫給 agent 的檔也只放英數
(defun cga:e (s / out c)
  (setq out "")
  (foreach c (vl-string->list s)
    (setq out (strcat out
                (if (and (< 32 c 127) (/= c 37))
                  (chr c)
                  (strcat "%" (cga:x4 c))))))
  out)

(defun cga:x4 (n / s d)
  (setq s "")
  (repeat 4
    (setq d (rem n 16) n (/ n 16) s (strcat (chr (if (> d 9) (+ d 55) (+ d 48))) s)))
  s)

(defun cga:say (s) (princ (strcat "\n" s)) (princ))

; ---- 清單 ----
(defun cga:file (tail)
  (strcat (getvar "DWGPREFIX") (vl-filename-base (getvar "DWGNAME")) tail))

; 一行一行讀。AutoCAD 的 read 遇到太長的字會整行讀不進來，所以長的字先切好放前面，一處放不下的分成好幾行、號碼一樣。
; 還是讀不進來的，記下是哪一處
(defun cga:take (l / it p)
  (setq it (vl-catch-all-apply 'read (list l)) p (car cga:items))
  (cond
    ((or (vl-catch-all-error-p it) (/= 'LIST (type it))) (setq cga:lost (cons (atoi (substr l 2)) cga:lost)))
    ((= "%" (car it))
      (setq cga:long (if (setq p (assoc (cadr it) cga:long)) (subst (append p (cddr it)) p cga:long) (cons (cdr it) cga:long))))
    ((cadr it) (setq cga:items (cons it cga:items)))
    ((= (car it) (car p))
      (setq cga:items (cons (list (car p) (cadr p) (append (caddr p) (caddr it)) (append (cadddr p) (cadddr it))) (cdr cga:items))))
    ((setq cga:lost (cons (car it) cga:lost)))))

; 少了一行的那一處不能只改一半：當成程式改不了的
(defun cga:mend (/ n p)
  (foreach n cga:lost
    (if (< 0 n)
      (setq p (assoc n cga:items)
            cga:items (if p
                        (subst (list n (cadr p) (caddr p) '(("X"))) p cga:items)
                        (cons (list n (cga:e "這一處太長，讀不進來。請看審圖頁，或請 agent 說給你聽") nil '(("X"))) cga:items))))))

; 清單換過就重讀，從頭開始
(defun cga:load (/ f l h it p k)
  (setq f (open (cga:file ".agent") "r"))
  (if (null f)
    (progn (cga:say "這張圖旁邊沒有清單。請 agent 跑 python cad.py acad 這張圖，再打一次") nil)
    (progn
      (setq l (read-line f))
      (if (/= l cga:head)
        (progn
          (setq h (read l))
          (if (or (/= (type h) 'LIST) (/= (car h) "CADAGENT") (/= (cadr h) 1))
            (progn (close f) (setq f nil) (cga:say "清單看不懂，可能是新版的程式寫的。請換成一起附的 cad-agent.lsp"))
            (progn
              (setq cga:head l cga:edits (= "EDITS" (nth 2 h))
                    cga:items nil cga:flat nil cga:done nil cga:fail nil cga:long nil cga:lost nil cga:i -1
                    l (read-line f) cga:tab (if cga:uni nil (read l)))
              (while (setq l (read-line f)) (if (< 2 (strlen l)) (cga:take l)))
              (cga:mend)
              (setq cga:items (reverse cga:items))
              (foreach it cga:items
                (setq k 0)
                (if (caddr it)
                  (foreach p (caddr it)
                    (setq k (1+ k) cga:flat (cons (list it p k (length (caddr it))) cga:flat)))
                  (setq cga:flat (cons (list it nil 1 1) cga:flat))))
              (setq cga:flat (reverse cga:flat))
              (cga:say (strcat (cga:s (nth 3 h)) "："
                               (itoa (length cga:items)) (if cga:edits " 處要改" " 項要看")))))))
      (if f (close f))
      (if (and f (null cga:flat)) (cga:say "清單是空的，沒有東西要看"))
      (and f cga:flat T))))

; ---- 走到那裡 ----
(defun cga:sheet (name / r)
  (if (/= (strcase (getvar "CTAB")) (strcase name))
    (setq r (vl-catch-all-apply 'setvar (list "CTAB" name))))
  (if (vl-catch-all-error-p r)
    (progn (cga:say (strcat "沒有「" name "」這張配置")) nil)
    (progn
      ; 配置裡有視埠開著的時候縮放會改到視埠的比例，一定先回到圖紙
      (if (and (= 0 (getvar "TILEMODE")) (/= 1 (getvar "CVPORT"))) (command "_.PSPACE"))
      T)))

(defun cga:grip (hs / ss e h)
  (setq ss (ssadd))
  (foreach h hs
    (if (and (setq e (handent h)) (entget e)) (vl-catch-all-apply 'ssadd (list e ss))))
  (if (< 0 (sslength ss)) (sssetfirst nil ss))
  (sslength ss))

; 四周畫一圈紅線，重生就不見，不會留在圖上
(defun cga:ring (a b / p q r s)
  (setq p (trans a 0 1) r (trans b 0 1)
        q (trans (list (car b) (cadr a) 0.0) 0 1)
        s (trans (list (car a) (cadr b) 0.0) 0 1))
  (grdraw p q 1) (grdraw q r 1) (grdraw r s 1) (grdraw s p 1))

; 位置：(配置 視窗左下 視窗右上 圈左下 圈右上 (編號 …))
(defun cga:go (p)
  (if (and p (cga:sheet (cga:s (nth 0 p))))
    (progn
      (command "_.ZOOM" "_W" (trans (nth 1 p) 0 1) (trans (nth 2 p) 0 1))
      (if (nth 5 p) (cga:grip (nth 5 p)))
      (cga:ring (nth 3 p) (nth 4 p)))))

(defun cga:show (/ q it)
  (setq q (nth cga:i cga:flat) it (car q))
  (cga:go (cadr q))
  (cga:say (strcat "[" (itoa (1+ cga:i)) "/" (itoa (length cga:flat)) "] " (cga:s (cadr it))
                   (if (< 1 (cadddr q)) (strcat "（第 " (itoa (caddr q)) " 個地方，共 " (itoa (cadddr q)) " 個）") "")
                   (if (cadr q) "" "（沒有指到哪裡，看說明就好）")))
  (cond
    ((null cga:edits))
    ((= "HALF" (cdr (assoc (car it) cga:fail))) (cga:say "能改的改好了，剩下的請照上面寫的自己改。下一處打 AIN"))
    ((member (car it) cga:done) (cga:say "這一處已經改好了。下一處打 AIN"))
    ((= "X" (car (car (cadddr it)))) (cga:say "這一處程式改不了，請照上面寫的自己改。下一處打 AIN"))
    ((= "W" (car (car (cadddr it)))) (cga:say "這一處不用動手。下一處打 AIN"))
    (T (cga:say "照改打 AIY，全部照改打 AIA，這處不改打 AIN 看下一處"))))

(defun cga:step (d / n)
  (setq n (length cga:flat) cga:i (+ cga:i d))
  (cond
    ((< cga:i 0) (setq cga:i 0) (cga:show) (cga:say "這是第一處"))
    ((>= cga:i n) (setq cga:i (1- n)) (cga:say "看完了，這是最後一處。回頭看打 AIB，看整份打 AIL"))
    (T (cga:show))))

; ---- 照清單改 ----
(defun cga:v (v) (if (or (= 'STR (type v)) (and (= 'LIST (type v)) (= "%" (car v)))) (cga:s v) v))

(defun cga:eq (a b)
  (cond
    ((and (numberp a) (numberp b)) (equal a b 1e-5))
    ((and (= (type a) 'LIST) (= (type b) 'LIST))
      (and (equal (car a) (car b) 1e-5) (equal (cadr a) (cadr b) 1e-5)
           (or (null (caddr a)) (null (caddr b)) (equal (caddr a) (caddr b) 1e-5))))
    (T (= a b))))

(defun cga:put (d c v / p)
  (if (setq p (assoc c d)) (subst (cons c v) p d) (append d (list (cons c v)))))

; 沒寫出來的欄位就是這個值
(setq cga:plain '((1 . "") (6 . "ByLayer") (39 . 0.0) (41 . 1.0) (48 . 1.0) (50 . 0.0) (51 . 0.0) (60 . 0) (62 . 256) (71 . 0) (72 . 0) (73 . 0) (370 . -1)))
(defun cga:now (d c) (if (assoc c d) (cdr (assoc c d)) (cdr (assoc c cga:plain))))

; 圖層、線型、字型、圖塊的名稱不分大小寫
(defun cga:same (c a b)
  (if (and (member c '(2 3 6 7 8)) (= 'STR (type a)) (= 'STR (type b)))
    (= (strcase a) (strcase b))
    (cga:eq a b)))

; 編號一樣，還要真的是同一個東西才動它
(defun cga:sure (d L / x)
  (not (vl-some (function (lambda (x) (not (cga:same (car x) (cga:now d (car x)) (cga:v (cadr x)))))) L)))

; 每個欄位：(代碼 舊 新)。舊的對不上就不動，全部已經是新的就說已經改好了
(defun cga:fields (e L / d x c cur new bad busy)
  (setq d (entget e) x d)
  (foreach c L
    (setq cur (cga:now d (car c)) new (cga:v (caddr c)))
    (cond
      ((and cur (cga:same (car c) cur new)))
      ((or (null cur) (cga:same (car c) cur (cga:v (cadr c)))) (setq busy T x (cga:put x (car c) new)))
      (T (setq bad T))))
  (cond
    (bad "MOVED")
    ((null busy) "SAME")
    ; 多行文字後面附著分欄的資料，整份送回去會蓋掉剛改的位置，所以先只送改到的
    ((= "MTEXT" (cdr (assoc 0 d)))
      (if (or (cga:send e (cga:few e L) L) (cga:send e (cga:own x) L)) "OK" "FAIL"))
    ((or (cga:send e x L) (cga:send e (cga:few e L) L)) "OK")
    ("FAIL")))

(defun cga:few (e L)
  (cons (cons -1 e) (mapcar (function (lambda (c) (cons (car c) (cga:v (caddr c))))) L)))

(defun cga:own (d / out)
  (while (and d (/= 101 (car (car d)))) (setq out (cons (car d) out) d (cdr d)))
  (reverse out))

; 改完再讀一次，每一個都是新的才算
(defun cga:send (e x L / d bad)
  (vl-catch-all-apply (function (lambda () (entmod x) (entupd e))))
  (setq d (entget e))
  (foreach c L (if (not (cga:same (car c) (cga:now d (car c)) (cga:v (caddr c)))) (setq bad T)))
  (not bad))

; 多行文字的內容太長會切成好幾段（3、3、…、1），多重引線的寫在 304
(defun cga:words (d / s p)
  (setq s "")
  (if (= "MULTILEADER" (cdr (assoc 0 d)))
    (cdr (assoc 304 d))
    (progn
      (foreach p d (if (member (car p) '(1 3)) (setq s (strcat s (cdr p)))))
      s)))

(defun cga:cut (s / out)
  (while (< 120 (strlen s))
    (setq out (cons (cons 3 (substr s 1 120)) out) s (substr s 121)))
  (reverse (cons (cons 1 s) out)))

(defun cga:text (e old new / d cur x p put)
  (setq d (entget e) cur (cga:words d) old (cga:s old) new (cga:s new))
  (cond
    ((or (null old) (null new)) "FAIL")
    ((= cur new) "SAME")
    ((/= cur old) "MOVED")
    ((= "MULTILEADER" (cdr (assoc 0 d)))
      ; OpenCAD 的 ActiveX 改引線的字，會連字高一起改掉
      (if (wcmatch (ver) "OpenCAD*")
        (vl-catch-all-apply (function (lambda () (entmod (list (cons -1 e) (cons 304 new))))))
        (vl-catch-all-apply (function (lambda () (vla-put-textstring (vlax-ename->vla-object e) new)))))
      (if (/= new (cga:words (entget e)))
        (vl-catch-all-apply (function (lambda () (entmod (subst (cons 304 new) (assoc 304 d) d)) (entupd e)))))
      (if (= new (cga:words (entget e))) "OK" "FAIL"))
    (T
      (foreach p (cga:own d)
        (if (member (car p) '(1 3))
          (if (null put) (setq put T x (append (reverse (cga:cut new)) x)))
          (setq x (cons p x))))
      (foreach p (list (cons (cons -1 e) (cga:cut new)) (reverse x))
        (if (/= new (cga:words (entget e)))
          (vl-catch-all-apply (function (lambda () (entmod p) (entupd e))))))
      (if (= new (cga:words (entget e))) "OK" "FAIL"))))

; 聚合線整串頂點一起換。頂點：((x y) 頭寬 尾寬 凸度)
(defun cga:corners (d / p out)
  (foreach p d (if (= 10 (car p)) (setq out (cons (list (cadr p) (caddr p)) out))))
  (reverse out))

(defun cga:onto (a b)
  (and (= (length a) (length b))
       (not (member nil (mapcar 'cga:eq a b)))))

(defun cga:poly (e old new / d cur x p put flag v)
  (setq d (entget e) cur (cga:corners d))
  (cond
    ((cga:onto cur (mapcar 'car (cdr new))) "SAME")
    ((not (cga:onto cur (mapcar 'car (cdr old)))) "MOVED")
    (T
      (foreach p d
        (cond
          ((= 90 (car p)) (setq x (cons (cons 90 (length (cdr new))) x)))
          ((= 70 (car p)) (setq x (cons (cons 70 (car new)) x)))
          ((= 10 (car p))
            (if (null put)
              (progn
                (setq put T)
                (foreach v (cdr new)
                  (setq x (cons (cons 10 (car v)) x) x (cons (cons 40 (nth 1 v)) x)
                        x (cons (cons 41 (nth 2 v)) x) x (cons (cons 42 (nth 3 v)) x))))))
          ((and put (member (car p) '(40 41 42 91))))
          (T (setq x (cons p x)))))
      (entmod (reverse x))
      (entupd e)
      (if (cga:onto (cga:corners (entget e)) (mapcar 'car (cdr new))) "OK" "FAIL"))))

; 清單重做過、上次加的還沒存檔時，同一個東西不要加兩次
(defun cga:twin (L / ss i d hit c)
  (setq ss (ssget "_X" (list (car L) (cons 8 (cga:s (cdr (assoc 8 L)))) (cons 410 (getvar "CTAB")))) i 0)
  (repeat (if ss (sslength ss) 0)
    (if (null hit)
      (progn
        (setq d (entget (ssname ss i)) hit T)
        (if (= "LWPOLYLINE" (cdr (car L)))
          (setq hit (cga:onto (cga:corners d) (cga:corners L)))
          (foreach c '(1 2 10 11 40)
            (if (and hit (assoc c L)
                     (not (and (= c 10) (or (/= 0 (cga:now L 72)) (/= 0 (cga:now L 73))) (= "TEXT" (cdr (car L)))))
                     (not (cga:same c (if (and (= c 1) (= "MTEXT" (cdr (car L)))) (cga:words d) (cdr (assoc c d)))
                                    (cga:v (cdr (assoc c L))))))
              (setq hit nil))))))
    (setq i (1+ i)))
  hit)

(defun cga:new (sheet L / p x)
  (cond
    ((not (cga:sheet (cga:s sheet))) "FAIL")
    ((cga:twin L) "SAME")
    (T
      (foreach p L
        (setq x (if (and (= 1 (car p)) (= "MTEXT" (cdr (car L))))
                  (append (reverse (cga:cut (cga:s (cdr p)))) x)
                  (cons (cons (car p) (cga:v (cdr p))) x))))
      (if (entmakex (reverse x)) "OK" "FAIL"))))

; 用指令建圖層：OpenCAD 用 entmake 建的話，同一批後面改的都不會存進檔案
(defun cga:layer (n c lt lw)
  (setq n (cga:s n) lt (cga:s lt))
  (if (tblsearch "LAYER" n)
    "SAME"
    (progn
      (command "_.-LAYER" "_N" n "_C" (itoa c) n "")
      (if (and (/= "CONTINUOUS" (strcase lt)) (tblsearch "LTYPE" lt)) (command "_.-LAYER" "_LT" lt n ""))
      (if (< -1 lw) (command "_.-LAYER" "_LW" (rtos (/ lw 100.0) 2 2) n ""))
      (if (tblsearch "LAYER" n) "OK" "FAIL"))))

(defun cga:one (o / k e)
  (setq k (car o))
  (cond
    ((= k "L") (cga:layer (nth 1 o) (nth 2 o) (nth 3 o) (nth 4 o)))
    ((= k "N") (cga:new (nth 1 o) (nth 2 o)))
    ((= k "X") "HAND")
    ((= k "W") "SELF")
    ((= k "G") (command "_.REGEN") "SAME")
    ((or (null (setq e (handent (cadr o)))) (null (entget e))) (if (= k "D") "SAME" "GONE"))
    ((not (cga:sure (entget e) (caddr o))) "MOVED")
    ((= 4 (logand 4 (cdr (assoc 70 (tblsearch "LAYER" (cdr (assoc 8 (entget e)))))))) "LOCK")
    ((= k "M") (cga:fields e (nth 3 o)))
    ((= k "T") (cga:text e (nth 3 o) (nth 4 o)))
    ((= k "P") (cga:poly e (nth 3 o) (nth 4 o)))
    ((= k "D") (entdel e) (if (and (setq e (handent (cadr o))) (entget e)) "FAIL" "OK"))
    ("HAND")))

; 一處可能有好幾個動作，最差的那個算數。能改的都改好、只剩要他自己動手的，是 HALF
(defun cga:do (it / r w o)
  (setq w "SAME")
  (foreach o (cadddr it)
    (setq r (vl-catch-all-apply 'cga:one (list o)))
    (if (vl-catch-all-error-p r) (setq r "FAIL"))
    (setq w
      (cond
        ((= r "SAME") w)
        ((member r '("OK" "SELF")) (if (member w '("SAME" "SELF")) r w))
        ((/= r "HAND") r)
        ((not (member w '("OK" "SAME"))) w)
        ((cdr (cadddr it)) "HALF")
        (r))))
  (setq cga:fail (vl-remove-if (function (lambda (x) (= (car x) (car it)))) cga:fail))
  (if (member w '("OK" "SAME" "SELF" "HALF")) (setq cga:done (cons (car it) cga:done)))
  (if (not (member w '("OK" "SAME" "SELF"))) (setq cga:fail (cons (cons (car it) w) cga:fail)))
  w)

(defun cga:why (w)
  (cond
    ((= w "OK") "改好了。不要的話打 U 復原")
    ((= w "SAME") "本來就已經是新的樣子，不用改")
    ((= w "SELF") "不用動手：邊線改好，它會自己跟著變。沒有跟上再重做")
    ((= w "HALF") "能改的改好了，剩下的請照說明自己改。不要的話打 U 復原")
    ((= w "MOVED") "沒有改：圖上現在的樣子跟清單寫的舊樣子不一樣，可能有人改過。請自己看，或請 agent 重做清單")
    ((= w "GONE") "沒有改：圖上找不到這個物件，可能刪掉了")
    ((= w "LOCK") "沒有改：它的圖層鎖住了，解鎖再打一次")
    ((= w "HAND") "這一處程式改不了，請照說明自己改")
    ("沒有改成，圖維持原樣。請照說明自己改")))

(defun cga:open () (command "_.UNDO" "_BE"))
(defun cga:shut () (command "_.UNDO" "_E"))

; ---- 指令 ----
; 不管怎麼結束，設定都放回去
(defun cga:run (fn / *error* ce os)
  (setq ce (getvar "CMDECHO") os (getvar "OSMODE"))
  (defun *error* (m)
    (if ce (setvar "CMDECHO" ce))
    (if os (setvar "OSMODE" os))
    (if (and m (not (wcmatch (strcase m) "*CANCEL*,*QUIT*,*BREAK*,*取消*,*中斷*"))) (cga:say (strcat "cad-agent: " m)))
    (princ))
  (if ce (setvar "CMDECHO" 0))
  (if os (setvar "OSMODE" 0))
  (apply fn nil)
  (if ce (setvar "CMDECHO" ce))
  (if os (setvar "OSMODE" os))
  (princ))

(defun c:AIN () (cga:run (function (lambda () (if (cga:load) (cga:step 1))))))
(defun c:AIB () (cga:run (function (lambda () (if (cga:load) (cga:step -1))))))

(defun c:AIL (/ n)
  (cga:run
    (function
      (lambda (/ it)
        (if (cga:load)
          (progn
            (foreach it cga:items
              (cga:say (strcat (itoa (car it))
                               (cond ((= "HALF" (cdr (assoc (car it) cga:fail))) " [剩下的自己改] ")
                                     ((member (car it) cga:done) " [好] ")
                                     ((assoc (car it) cga:fail) " [沒改成] ")
                                     (" "))
                               (cga:s (cadr it)))))
            (setq n (getint "\n跳到第幾項 <不跳>: "))
            (if n
              (progn
                (setq cga:i 0)
                (while (and (nth cga:i cga:flat) (/= n (car (car (nth cga:i cga:flat))))) (setq cga:i (1+ cga:i)))
                (if (nth cga:i cga:flat)
                  (cga:show)
                  (progn (setq cga:i -1) (cga:say "沒有這一項")))))))))))

; 看到的這一處照改。改過了再打一次（或按 Enter），就跳到下一處
(defun c:AIY ()
  (cga:run
    (function
      (lambda (/ it w)
        (if (cga:load)
          (progn
            (setq it (if (< -1 cga:i) (car (nth cga:i cga:flat))))
            (cond
              ((null cga:edits) (cga:say "這份清單只有要看的，沒有要改的。下一處打 AIN"))
              ((or (null it) (member (car it) cga:done) (= "X" (car (car (cadddr it))))) (cga:step 1))
              (T
                (cga:open)
                (setq w (cga:do it))
                (cga:shut)
                (cga:say (strcat "[" (itoa (1+ cga:i)) "/" (itoa (length cga:flat)) "] " (cga:why w)
                                 (if (member (car it) cga:done) "。按 Enter 看下一處" "")))))))))))

(defun c:AIA ()
  (cga:run
    (function
      (lambda (/ tab it w ok same self bad)
        (if (cga:load)
          (if (null cga:edits)
            (cga:say "這份清單只有要看的，沒有要改的。下一處打 AIN")
            (progn
              (setq ok 0 same 0 self 0 tab (getvar "CTAB"))
              (cga:open)
              (foreach it cga:items
                (if (not (member (car it) cga:done))
                  (progn
                    (setq w (cga:do it))
                    (cond ((= w "OK") (setq ok (1+ ok)))
                          ((= w "SAME") (setq same (1+ same)))
                          ((= w "SELF") (setq self (1+ self)))
                          (T (setq bad (cons (cons it w) bad)))))))
              (cga:sheet tab)
              (cga:shut)
              (cga:say (strcat "改好 " (itoa ok) " 處"
                               (if (< 0 same) (strcat "，本來就是新的 " (itoa same) " 處") "")
                               (if (< 0 self) (strcat "，會自己跟著變的 " (itoa self) " 處") "")
                               (if bad (strcat "，還要你看的 " (itoa (length bad)) " 處：") "。全部一起復原打 U")))
              (foreach w (reverse bad)
                (cga:say (strcat "  第 " (itoa (car (car w))) " 處　" (cga:why (cdr w)))))
              (if bad (cga:say "打 AIL 看是哪幾處，輸入號碼就跳過去")))))))))

; 屬性選不到，換成它的圖塊
(defun cga:out (h / d e)
  (setq d (entget (handent h)))
  (if (and (= "ATTRIB" (cdr (assoc 0 d))) (= 'ENAME (type (setq e (cdr (assoc 330 d))))) (= "INSERT" (cdr (assoc 0 (entget e)))))
    (cdr (assoc 5 (entget e)))
    h))

; 跳到編號。圖塊裡面的（2CF.1）跳到那個圖塊
(defun c:AIG (/ s)
  (setq s (getstring "\n編號，像 2D7；好幾個用逗號分開: "))
  (cga:run
    (function
      (lambda (/ L w c e tab n)
        (setq w "")
        (foreach c (append (vl-string->list (strcase s)) '(44))
          (cond
            ((or (< 47 c 58) (< 64 c 71) (= c 46) (= c 124)) (setq w (strcat w (chr c))))
            ((/= w "") (setq L (cons w L) w ""))))
        (setq L (mapcar (function (lambda (w / k) (if (setq k (vl-string-search "." w)) (substr w 1 k) w))) (reverse L)))
        (foreach w L
          (cond
            ((vl-string-search "|" w) (cga:say (strcat "#" w " 在外部參照的底圖裡，這裡選不到")))
            ((or (null (setq e (handent w))) (null (entget e))) (cga:say (strcat "這張圖沒有 #" w)))
            ((null tab)
              (setq tab (cond ((cdr (assoc 410 (entget e)))) ("Model")) n (list w)))
            ((= tab (cond ((cdr (assoc 410 (entget e)))) ("Model"))) (setq n (cons w n)))
            (T (cga:say (strcat "#" w " 在另一張配置「" (cdr (assoc 410 (entget e))) "」，分開跳")))))
        (setq n (mapcar 'cga:out n))
        (if (and n (cga:sheet tab) (< 0 (cga:grip n)))
          (progn
            (command "_.ZOOM" "_O" (cadr (ssgetfirst)) "")
            (command "_.ZOOM" "0.35x")
            (cga:grip n)
            (cga:say (strcat "#" (car n) " " (cdr (assoc 0 (entget (handent (car n)))))
                             " [" (cdr (assoc 8 (entget (handent (car n))))) "]"
                             (if (cdr n) (strcat "，一共 " (itoa (length n)) " 個") "")))))))))

; 存檔以後又動過沒有。只是縮放、換頁籤不算
(defun cga:dirty (/ n) (and (setq n (getvar "DBMOD")) (/= 0 (logand n 39))))

; 記一筆給 agent：選了什麼、在哪一張、畫面的範圍、他說的話。一直往後加，agent 看完會清掉
(defun cga:tell (ss say n / f i d c h w)
  (setq f (open (cga:file ".picked") "a"))
  (if (null f)
    (progn (cga:say "這張圖的資料夾寫不進去。先把圖存到自己的資料夾") nil)
    (progn
      (setq c (trans (getvar "VIEWCTR") 1 0) h (getvar "VIEWSIZE") w (getvar "SCREENSIZE")
            w (* h (/ (car w) (cadr w))))
      (write-line (strcat "CADPICK 1 " (itoa (if ss (sslength ss) 0)) " " (if (cga:dirty) "1" "0") " "
                          (rtos (getvar "CDATE") 2 6)) f)
      ; 在配置裡點進視埠的時候，選到的和看到的都是模型空間
      (write-line (strcat "SHEET " (cga:e (if (and (= 0 (getvar "TILEMODE")) (/= 1 (getvar "CVPORT"))) "Model" (getvar "CTAB")))) f)
      (write-line (strcat "VIEW " (rtos (- (car c) (/ w 2)) 2 6) " " (rtos (- (cadr c) (/ h 2)) 2 6) " "
                          (rtos (+ (car c) (/ w 2)) 2 6) " " (rtos (+ (cadr c) (/ h 2)) 2 6)) f)
      (if n (write-line (strcat "ITEM " (itoa n)) f))
      (if (and say (/= "" say)) (write-line (strcat "SAY " (cga:e say)) f))
      (setq i 0)
      (repeat (if ss (sslength ss) 0)
        (setq d (entget (ssname ss i)) i (1+ i))
        (write-line (strcat (cdr (assoc 5 d)) " " (cdr (assoc 0 d))) f))
      (close f)
      (if (cga:dirty) (cga:say "這張圖改了還沒存檔，agent 看到的是上次存的。先存檔再叫它看"))
      T)))

(defun c:AIS (/ ss say)
  (setq ss (ssget "_I"))
  (if (null ss)
    (progn
      (cga:say "選要給 agent 看的東西，選完按 Enter。什麼都不選直接按 Enter，就是現在畫面上這一塊")
      (setq ss (ssget))))
  (setq say (getstring T "\n要它做什麼，寫一句（可以不寫，直接按 Enter）: "))
  (cga:run
    (function
      (lambda ()
        (if (cga:tell ss say nil)
          (progn
            (cga:say (strcat (if ss (strcat "記下 " (itoa (sslength ss)) " 個") "記下現在畫面上這一塊")
                             "了。可以接著記下一筆；記完回去跟 agent 說「照我在圖上交代的做」"))
            (sssetfirst nil nil)))))))

; 對現在這一處說一句話，像「這是故意的，業主要求」
(defun c:AIR (/ say q)
  (cga:run
    (function
      (lambda ()
        (if (cga:load)
          (if (< cga:i 0)
            (cga:say "還沒有看到哪一處。先打 AIN")
            (progn
              (setq q (nth cga:i cga:flat))
              (setq say (getstring T (strcat "\n第 " (itoa (car (car q))) " 項要說什麼: ")))
              (if (and (/= "" say) (cga:tell nil say (car (car q))))
                (cga:say "記下了。下一處打 AIN；看完回去跟 agent 說「看我在圖上說的」")))))))))

(defun cga:help ()
  (cga:say "cad-agent 載入了。清單由 agent 寫在圖旁邊，圖要先存過檔")
  (cga:say "  AIN 下一處　AIB 上一處　AIL 整份清單　（按 Enter 重複上一個指令）")
  (cga:say "  AIY 這一處照改　AIA 全部照改　不要就打 U 復原")
  (cga:say "  AIS 選起來交代 agent　AIR 對這一處說一句話　AIG 跳到編號")
  (princ))
(defun c:AIH () (cga:help))
(cga:help)
(princ)
