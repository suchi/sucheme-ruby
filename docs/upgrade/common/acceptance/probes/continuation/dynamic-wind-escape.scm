;;; title: dynamic-windと脱出
;;; standard: r5rs
;;; expect: (escaped (in out))
(define path '())
(define (add s) (set! path (cons s path)))
(define v
  (call-with-current-continuation
   (lambda (k)
     (dynamic-wind (lambda () (add 'in))
                   (lambda () (k 'escaped))
                   (lambda () (add 'out))))))
(display (list v (reverse path)))
