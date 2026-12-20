;;; title: when・unless・letrec*
;;; standard: r7rs
;;; expect: yesno2
(when #t (display "yes"))
(unless #f (display "no"))
(display (letrec* ((a 1) (b (+ a 1))) b))
