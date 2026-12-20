;;; title: 非末尾再帰の深さ100万
;;; standard: none
;;; expect: 1000000
(define (count n) (if (= n 0) 0 (+ 1 (count (- n 1)))))
(display (count 1000000))
