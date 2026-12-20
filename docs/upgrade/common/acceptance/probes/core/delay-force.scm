;;; title: delayとforce(結果のメモ化)
;;; standard: r5rs
;;; expect: (1 1)
(define count 0)
(define p (delay (begin (set! count (+ count 1)) count)))
(force p)
(display (list (force p) count))
