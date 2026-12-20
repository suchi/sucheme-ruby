;;; title: バイトベクタ
;;; standard: r7rs
;;; expect: (2 2 "AB" 65 4)
(write (list (bytevector-u8-ref (bytevector 1 2 3) 1)
             (bytevector-length (bytevector 1 2))
             (utf8->string (bytevector 65 66))
             (bytevector-u8-ref (string->utf8 "A") 0)
             (bytevector-length (make-bytevector 4 0))))
