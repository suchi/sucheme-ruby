;;; title: string-set!・set-car!・set-cdr!
;;; standard: r5rs
;;; expect: ("aba" (x 2 3 4))
(define s (make-string 3 #\a))
(string-set! s 1 #\b)
(define p (list 1 2 3))
(set-car! p 'x)
(set-cdr! (cdr (cdr p)) '(4))
(write (list s p))
