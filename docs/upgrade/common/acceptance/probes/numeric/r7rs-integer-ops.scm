;;; title: exact-integer-sqrt・square・exact
;;; standard: r7rs
;;; expect: ((4 1) 25 2)
(display (list (call-with-values (lambda () (exact-integer-sqrt 17)) list) (square 5) (exact 2.0)))
