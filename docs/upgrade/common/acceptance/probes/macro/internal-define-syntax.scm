;;; title: 本体の中のdefine-syntax
;;; standard: r7rs
;;; expect: 10
(define (f x)
  (define-syntax twice (syntax-rules () ((_ e) (begin e e))))
  (define n 0)
  (twice (set! n (+ n x)))
  n)
(display (f 5))
