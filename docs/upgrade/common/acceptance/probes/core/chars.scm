;;; title: 文字の基本手続き
;;; standard: r5rs
;;; expect: (97 32 10 65 65 no)
(display (list (char->integer #\a) (char->integer #\space) (char->integer #\newline)
               (char->integer #\A) (char->integer (char-upcase #\a))
               (if (char-alphabetic? #\3) 'yes 'no)))
