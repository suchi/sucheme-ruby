;;; title: 衛生性: tmpという名前の変数をswap!する
;;; standard: r5rs
;;; expect: (2 1)
(define-syntax swap!
  (syntax-rules ()
    ((_ a b) (let ((tmp a)) (set! a b) (set! b tmp)))))
(define tmp 1)
(define other 2)
(swap! tmp other)
(display (list tmp other))
