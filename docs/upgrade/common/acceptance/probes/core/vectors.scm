;;; title: ベクタの基本手続き
;;; standard: r5rs
;;; expect: (#(0 x 0) 3 (1 2 3) #(1 2) c)
(define v (make-vector 3 0))
(vector-set! v 1 'x)
(write (list v (vector-length v) (vector->list '#(1 2 3)) (list->vector '(1 2)) (vector-ref '#(a b c) 2)))
