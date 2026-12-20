;;; title: 再帰的なマクロと入れ子の省略記号
;;; standard: r5rs
;;; expect: 2
;;; expect: ((x (1 2)) (y ()) (z (3)))
(define-syntax my-let*
  (syntax-rules ()
    ((_ () body ...) (let () body ...))
    ((_ ((x v) rest ...) body ...) (let ((x v)) (my-let* (rest ...) body ...)))))
(define-syntax tabulate
  (syntax-rules ()
    ((_ (k v ...) ...) '((k (v ...)) ...))))
(display (my-let* ((a 1) (b (+ a 1))) (* a b)))
(newline)
(display (tabulate (x 1 2) (y) (z 3)))
