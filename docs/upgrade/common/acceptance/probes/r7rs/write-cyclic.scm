;;; title: 循環リストのwrite(データムラベル。ラベルの番号は問わず、読み戻して確かめる)
;;; standard: r7rs
;;; expect: (#t 1 2 #t)
(define x (list 1 2))
(set-cdr! (cdr x) x)
(define s (let ((p (open-output-string))) (write x p) (get-output-string p)))
(define y (read (open-input-string s)))
(display (list (char=? (string-ref s 0) #\#) (car y) (cadr y) (eq? y (cddr y))))
