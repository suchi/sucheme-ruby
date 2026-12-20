;;; title: 100万要素のリストへのmap
;;; standard: none
;;; expect: 1000000
(define (iota n) (let loop ((i (- n 1)) (acc '())) (if (< i 0) acc (loop (- i 1) (cons i acc)))))
(display (length (map (lambda (x) (+ x 1)) (iota 1000000))))
