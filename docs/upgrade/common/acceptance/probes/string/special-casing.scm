;;; title: 特殊な大文字小文字の変換(ßなど)
;;; standard: r7rs
;;; kind: observe
(display (list (string-upcase "straße") (string-downcase "ÄÖÜ") (string-foldcase "Straße")))
