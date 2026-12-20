;;; title: doループ(100万回)
;;; standard: r5rs
;;; expect: 499999500000
(display (do ((i 0 (+ i 1)) (s 0 (+ s i))) ((= i 1000000) s)))
