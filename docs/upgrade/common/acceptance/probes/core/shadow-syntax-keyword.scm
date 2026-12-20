;;; title: 局所変数による構文キーワード名の束縛し直し
;;; standard: r7rs
;;; expect: (shadowed q)
(define (f if) (if 1 2 3))
(display (list (f (lambda (a b c) 'shadowed))
               (let ((quote (lambda (x) 'q))) (quote 5))))
