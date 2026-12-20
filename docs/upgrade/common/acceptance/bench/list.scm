;;; title: 1万要素のリストへのmap・filter・合計を20回
;;; standard: none
;;; expect: 1499700000
(define (iota n)
  (let loop ((i (- n 1)) (acc '()))
    (if (< i 0) acc (loop (- i 1) (cons i acc)))))
(define (filter p l)
  (let loop ((l l) (acc '()))
    (cond ((null? l) (reverse acc))
          ((p (car l)) (loop (cdr l) (cons (car l) acc)))
          (else (loop (cdr l) acc)))))
(define (sum l)
  (let loop ((l l) (s 0))
    (if (null? l) s (loop (cdr l) (+ s (car l))))))
(define (run k acc)
  (if (= k 0)
      acc
      (run (- k 1) (+ acc (sum (filter even? (map (lambda (x) (* x 3)) (iota 10000))))))))
(display (run 20 0))
