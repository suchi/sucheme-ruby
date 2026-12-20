;;; title: 非末尾再帰の深さ1万
;;; standard: none
;;; expect: 10000
(define (count n) (if (= n 0) 0 (+ 1 (count (- n 1)))))
(display (count 10000))
