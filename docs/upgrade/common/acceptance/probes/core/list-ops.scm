;;; title: リスト操作(append・reverse・list-tailなど)
;;; standard: r5rs
;;; expect: ((1 2 3 4 . 5) (3 2 1) (c d) b 3 #f)
(write (list (append '(1) '(2 3) '() '(4 . 5))
             (reverse '(1 2 3))
             (list-tail '(a b c d) 2)
             (list-ref '(a b c) 1)
             (length '(1 2 3))
             (list? '(1 . 2))))
