;;; title: 正確数と不正確数
;;; standard: r5rs
;;; expect: (#t #t 2 #f #t)
(display (list (exact? (/ 4 2))
               (inexact? (exact->inexact 1))
               (inexact->exact (floor 2.5))
               (exact? (+ 1 0.5))
               (inexact? (max 1 2.0))))
