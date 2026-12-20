;;; title: 継続への再突入
;;; standard: r5rs
;;; expect: (2 1 0)
(define (test)
  (let ((r '()) (k #f) (n 0))
    (let ((v (call-with-current-continuation (lambda (c) (set! k c) 0))))
      (set! r (cons v r)))
    (set! n (+ n 1))
    (if (< n 3) (k n))
    r))
(display (test))
