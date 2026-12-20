;;; title: guardとraise
;;; standard: r7rs
;;; expect: ((caught boom) sym)
(display (list (guard (e (#t (list 'caught e))) (raise 'boom))
               (guard (e ((string? e) 'str) ((symbol? e) 'sym)) (raise 'x))))
