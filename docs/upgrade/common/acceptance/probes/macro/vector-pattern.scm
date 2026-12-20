;;; title: ベクタのパターン
;;; standard: r5rs
;;; expect: x
(define-syntax vfirst (syntax-rules () ((_ #(a b ...)) 'a)))
(display (vfirst #(x y z)))
