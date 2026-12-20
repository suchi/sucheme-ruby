;;; title: どの節にも合わないguardは外へ再送出する
;;; standard: r7rs
;;; expect: (outer sym)
(display (guard (e (#t (list 'outer e)))
           (guard (e ((eq? e 'other) 'inner))
             (raise 'sym))))
