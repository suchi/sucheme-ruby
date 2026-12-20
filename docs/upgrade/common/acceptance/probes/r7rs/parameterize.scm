;;; title: make-parameter(変換手続きつき)とparameterize
;;; standard: r7rs
;;; expect: (20 6 20)
(define p (make-parameter 10 (lambda (x) (* x 2))))
(display (list (p) (parameterize ((p 3)) (p)) (p)))
