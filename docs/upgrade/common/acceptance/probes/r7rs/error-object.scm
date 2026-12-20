;;; title: errorとエラーオブジェクト
;;; standard: r7rs
;;; expect: ("bad thing" (1 2))
(write (guard (e ((error-object? e) (list (error-object-message e) (error-object-irritants e))))
         (error "bad thing" 1 2)))
