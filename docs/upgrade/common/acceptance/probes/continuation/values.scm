;;; title: valuesとcall-with-values
;;; standard: r5rs
;;; expect: (3 -1)
(display (list (call-with-values (lambda () (values 1 2)) +)
               (call-with-values * -)))
