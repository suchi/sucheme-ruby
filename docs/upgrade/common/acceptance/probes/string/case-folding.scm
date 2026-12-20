;;; title: 大文字小文字の変換と比較
;;; standard: r7rs
;;; expect: ("ABC" "abc" "abc" #t #\a 7)
(write (list (string-upcase "abc")
             (string-downcase "ABC")
             (string-foldcase "AbC")
             (string-ci=? "abc" "ABC")
             (char-foldcase #\A)
             (digit-value #\7)))
