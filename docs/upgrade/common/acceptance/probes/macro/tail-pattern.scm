;;; title: 省略記号の後ろのパターン (a ... z)
;;; standard: r7rs
;;; expect: 3
(define-syntax last-of (syntax-rules () ((_ a ... z) 'z)))
(display (last-of 1 2 3))
