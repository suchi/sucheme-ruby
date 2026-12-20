;;; title: 参照透過性: 利用側でifを束縛し直してもマクロのifは変わらない
;;; standard: r5rs
;;; expect: ok
(define-syntax my-unless (syntax-rules () ((_ c e) (if c #f e))))
(display (let ((if list)) (my-unless #f 'ok)))
