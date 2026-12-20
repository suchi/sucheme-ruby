;;; title: 省略記号のエスケープ (... ...)
;;; standard: r7rs
;;; expect: (1 2 3)
(define-syntax def-list-macro
  (syntax-rules ()
    ((_ name) (define-syntax name (syntax-rules () ((_ args (... ...)) (list args (... ...))))))))
(def-list-macro mylist)
(display (mylist 1 2 3))
