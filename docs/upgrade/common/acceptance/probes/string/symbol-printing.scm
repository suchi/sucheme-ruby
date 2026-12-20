;;; title: 空白を含むシンボルのwrite
;;; standard: r7rs
;;; kind: observe
(write (list (string->symbol "Hello World") 'abc))
