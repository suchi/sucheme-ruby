;;; title: 実行時エラー(car of ())の出力と終了コード
;;; standard: none
;;; kind: observe
(display "before")
(newline)
(car '())
(display "after")
