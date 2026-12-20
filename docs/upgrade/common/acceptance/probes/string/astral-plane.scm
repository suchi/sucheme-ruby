;;; title: 基本多言語面の外の文字(絵文字)の長さと文字コード
;;; standard: r7rs
;;; kind: observe
(display (list (string-length "😀") (string-length "日本") (char->integer (string-ref "😀" 0))))
