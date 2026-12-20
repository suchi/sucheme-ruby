;;; title: 100万回の末尾再帰ループ
;;; standard: none
;;; expect: 499999500000
(define (loop i acc) (if (= i 1000000) acc (loop (+ i 1) (+ acc i))))
(display (loop 0 0))
