;;; title: case-lambda
;;; standard: r7rs
;;; expect: (0 1 4)
(define f (case-lambda (() 0) ((x) 1) ((x y . z) (+ 2 (length z)))))
(display (list (f) (f 'a) (f 'a 'b 'c 'd)))
