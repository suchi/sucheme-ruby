;;; title: R7RSで増えたリスト手続き
;;; standard: r7rs
;;; expect: ((1 2) (1 x 3) (2 b) (2 3) (z z) (11 22))
(write (list (list-copy '(1 2))
             (let ((l (list 1 2 3))) (list-set! l 1 'x) l)
             (assoc 2.0 '((1 a) (2 b)) =)
             (member 2.0 '(1 2 3) =)
             (make-list 2 'z)
             (map + '(1 2 3) '(10 20))))
