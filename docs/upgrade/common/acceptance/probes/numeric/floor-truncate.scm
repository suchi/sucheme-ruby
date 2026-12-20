;;; title: floor/・truncate/・exact-integer?
;;; standard: r7rs
;;; expect: ((-4 1) (-3 -1) -4 #t #f)
(display (list (call-with-values (lambda () (floor/ -7 2)) list)
               (call-with-values (lambda () (truncate/ -7 2)) list)
               (floor-quotient 7 -2)
               (exact-integer? 5)
               (exact-integer? 5.0)))
