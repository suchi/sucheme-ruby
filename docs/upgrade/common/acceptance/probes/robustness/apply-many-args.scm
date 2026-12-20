;;; title: 10万個の引数でのapply
;;; standard: none
;;; expect: 4999950000
(define (iota n) (let loop ((i (- n 1)) (acc '())) (if (< i 0) acc (loop (- i 1) (cons i acc)))))
(display (apply + (iota 100000)))
