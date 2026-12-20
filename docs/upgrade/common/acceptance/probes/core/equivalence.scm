;;; title: eq?・eqv?・equal?
;;; standard: r5rs
;;; expect: (#t #f #t #t #t #f)
(write (list (eqv? 'a 'a)
             (eqv? 1.0 1)
             (equal? '(1 (2 #(3))) '(1 (2 #(3))))
             (eq? '() '())
             (equal? "abc" "abc")
             (eqv? (make-string 1 #\a) (make-string 1 #\a))))
