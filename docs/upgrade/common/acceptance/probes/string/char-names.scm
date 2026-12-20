;;; title: 文字の名前と16進表記
;;; standard: r7rs
;;; expect: (7 0 955 65 127)
(display (list (char->integer #\alarm) (char->integer #\null) (char->integer #\x3bb)
               (char->integer #\x41) (char->integer #\delete)))
