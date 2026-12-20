;;; title: 参照透過性: マクロ内の自由識別子は定義時の束縛を指す
;;; standard: r5rs
;;; expect: 42
(define (helper x) (* x 2))
(define-syntax double (syntax-rules () ((_ e) (helper e))))
(display (let ((helper (lambda (x) 'shadowed))) (double 21)))
