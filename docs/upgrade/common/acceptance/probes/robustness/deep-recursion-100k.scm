;;; title: 非末尾再帰の深さ10万
;;; standard: none
;;; expect: 100000
(define (count n) (if (= n 0) 0 (+ 1 (count (- n 1)))))
(display (count 100000))
