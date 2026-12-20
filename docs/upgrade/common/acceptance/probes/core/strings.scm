;;; title: 文字列の基本手続き
;;; standard: r5rs
;;; expect: ("abcd" "el" abc "xyz" 42 255 less 5)
(write (list (string-append "ab" "cd")
             (substring "hello" 1 3)
             (string->symbol "abc")
             (symbol->string 'xyz)
             (string->number "42")
             (string->number (number->string 255 16) 16)
             (if (string<? "apple" "banana") 'less 'not-less)
             (string-length "hello")))
