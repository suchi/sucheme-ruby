;;; title: number->stringとstring->numberの基数
;;; standard: r5rs
;;; expect: (255 "1010" 255 #f -17 5)
(write (list (string->number (number->string 255 16) 16)
             (number->string 10 2)
             (string->number "#xff")
             (string->number "abc")
             (string->number "-17")
             (string->number "101" 2)))
