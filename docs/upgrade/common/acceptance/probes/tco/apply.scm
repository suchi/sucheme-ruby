;;; title: applyによる末尾呼び出し(30万回)
;;; standard: r5rs
;;; expect: done
(define (f n) (if (= n 0) 'done (apply f (list (- n 1)))))
(display (f 300000))
