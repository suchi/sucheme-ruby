;;; title: 数値の接頭辞 #e #x #b #o
;;; standard: r5rs
;;; expect: (3/2 31 5 15 #t)
(display (list #e1.5 #x1F #b101 #o17 (exact? #e1.5)))
