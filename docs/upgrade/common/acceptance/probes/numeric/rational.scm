;;; title: 有理数
;;; standard: none
;;; expect: (1/3 1/2 #t 1 3 2)
(display (list (/ 1 3) (+ 1/3 1/6) (exact? 1/2) (* 2/3 3/2) (numerator 6/4) (denominator 6/4)))
