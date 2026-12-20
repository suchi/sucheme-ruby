;;; title: 内部定義
;;; standard: r5rs
;;; expect: 40
(define (f x)
  (define a 10)
  (define (g y) (* y a))
  (g x))
(display (f 4))
