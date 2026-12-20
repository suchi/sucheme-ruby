;;; title: nan?・infinite?・finite?
;;; standard: r7rs
;;; expect: (#t #t #t)
(display (list (nan? (/ 0. 0.)) (infinite? (/ 1. 0.)) (finite? 1.5)))
