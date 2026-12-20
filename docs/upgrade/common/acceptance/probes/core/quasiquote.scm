;;; title: 準クォート(スプライス・ベクタ・入れ子)
;;; standard: r5rs
;;; expect: (a 5 1 2 b)
;;; expect: #(1 5)
;;; expect: #t
(define x 5)
(define l '(1 2))
(write `(a ,x ,@l b))
(newline)
(write `#(1 ,x))
(newline)
(write (equal? `(a `(b ,(c ,(+ 1 2)))) '(a `(b ,(c 3)))))
