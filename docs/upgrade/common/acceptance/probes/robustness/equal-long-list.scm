;;; title: 10万要素のリストのequal?
;;; standard: none
;;; expect: #t
(define (iota n) (let loop ((i (- n 1)) (acc '())) (if (< i 0) acc (loop (- i 1) (cons i acc)))))
(display (equal? (iota 100000) (iota 100000)))
