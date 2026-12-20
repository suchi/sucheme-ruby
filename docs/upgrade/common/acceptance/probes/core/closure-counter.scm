;;; title: クロージャによるカウンタ
;;; standard: r5rs
;;; expect: 3
(define (make-counter)
  (let ((n 0))
    (lambda () (set! n (+ n 1)) n)))
(define c (make-counter))
(c)
(c)
(display (c))
