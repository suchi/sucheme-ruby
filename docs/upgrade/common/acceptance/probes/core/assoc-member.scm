;;; title: assq・assv・assoc・memq・member・memv
;;; standard: r5rs
;;; expect: ((b 2) (2 . two) ("b" . 2) (c d) ((1) (2)) #f)
(write (list (assq 'b '((a 1) (b 2)))
             (assv 2 '((1 . one) (2 . two)))
             (assoc "b" '(("a" . 1) ("b" . 2)))
             (memq 'c '(a b c d))
             (member '(1) '((0) (1) (2)))
             (memv 5 '(1 2))))
