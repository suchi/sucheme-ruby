;;; title: Unicode文字列
;;; standard: r7rs
;;; expect: (3 26412 196 (955 120))
(display (list (string-length "日本語")
               (char->integer (string-ref "日本語" 1))
               (char->integer (char-upcase #\ä))
               (map char->integer (string->list "λx"))))
