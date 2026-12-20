;;; title: #true・#falseとboolean=?
;;; standard: r7rs
;;; expect: (#t #f #t)
(display (list #true #false (boolean=? #t #t)))
