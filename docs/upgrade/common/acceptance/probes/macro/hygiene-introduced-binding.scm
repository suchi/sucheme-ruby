;;; title: 衛生性: マクロが導入した束縛が利用者の変数を捕まえない
;;; standard: r5rs
;;; expect: 5
(define-syntax my-or
  (syntax-rules ()
    ((_) #f)
    ((_ e) e)
    ((_ e r ...) (let ((t e)) (if t t (my-or r ...))))))
(display (let ((t 5)) (my-or #f t)))
