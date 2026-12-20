;;; title: define-valuesとlet*-values
;;; standard: r7rs
;;; expect: (1 2 (3 4) 3)
(define-values (a b . c) (values 1 2 3 4))
(display (list a b c (let*-values (((x y) (values 1 2)) ((z) (values (+ x y)))) z)))
