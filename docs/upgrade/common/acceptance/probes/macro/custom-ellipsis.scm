;;; title: 省略記号の別名 (syntax-rules ::: ...)
;;; standard: r7rs
;;; expect: (1 2)
(define-syntax my-list (syntax-rules ::: () ((_ x :::) (list x :::))))
(display (my-list 1 2))
