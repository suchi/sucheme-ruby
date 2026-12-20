;;; title: call/ccによる脱出
;;; standard: r5rs
;;; expect: -3
(display
 (call-with-current-continuation
  (lambda (k)
    (for-each (lambda (x) (if (negative? x) (k x))) '(54 0 37 -3 245 19))
    #t)))
