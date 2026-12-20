;;; title: 自己末尾再帰(100万回)
;;; standard: r5rs
;;; expect: done
(define (loop i) (if (< i 1000000) (loop (+ i 1)) 'done))
(display (loop 0))
