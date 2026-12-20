;;; title: リテラル識別子(for x in ...)
;;; standard: r5rs
;;; expect: 102030
(define-syntax for
  (syntax-rules (in)
    ((_ x in lst body ...) (for-each (lambda (x) body ...) lst))))
(for y in '(1 2 3) (display (* y 10)))
