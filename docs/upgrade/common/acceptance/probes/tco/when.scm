;;; title: whenの中の末尾呼び出し(30万回)
;;; standard: r7rs
;;; expect: done
(define (f n) (when (> n 0) (f (- n 1))))
(f 300000)
(display 'done)
