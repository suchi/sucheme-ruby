#!/bin/sh
# PreToolUse hook that denies requests for a GitHub Copilot code review.
#
# Copilot のレビューの依頼は、依頼した人のアカウントの GitHub の AI の利用枠を使い、
# 差分が大きいほど多く使う。この運用ではコードレビューを自前の敵対的レビューで行い、
# Copilot には依頼しないので、エージェントが依頼しようとしたら止める。
# 止めるもの: gh pr create/edit のレビュアーの指定、gh api や curl での requested_reviewers への
# 書き込み、GraphQL の requestReviews、GitHub の MCP サーバの request_copilot_review と、
# create_pull_request・update_pull_request の reviewers。どれも copilot を名指しするときだけ止める。
#
# 限界: コマンドの文字列を正規表現で照らす補助の防御である。変数、別名、スクリプト、
# ほかの道具を経由する書き方や、GraphQL でノード ID だけで指名する書き方は止められない。
# 区切りと照合は引用符を考えない(gh の前の引用符も境界とみなす)。そのため、引用符の中に依頼の形を
# 書いた無害なコマンド(python3 -c "print('gh pr edit 1 -r copilot')" など)も止める。
# GitHub の側で依頼できなくする設定ではない。
#
# jq が要る。jq がないか、入力を読めないときは、許さずに確認を求める。

input=$(cat)

emit() {
  # $1: permission decision (deny|ask), $2: reason (escaped by jq)
  jq -cn --arg decision "$1" --arg reason "$2" \
    '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: $decision, permissionDecisionReason: $reason}}'
  exit 0
}

if ! command -v jq >/dev/null 2>&1; then
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"jq is required by this hook but was not found."}}\n'
  exit 0
fi

reason="Requesting a GitHub Copilot code review is not allowed here: it spends the account's GitHub AI credits. Use the adversarial review by a fresh subagent instead. If this command is not a review request, it only matched this hook's text patterns; write it another way (for example, keep such text in a file)."

tool=$(printf '%s' "$input" | jq -r '.tool_name // empty' 2>/dev/null) ||
  emit ask "Failed to parse the hook payload as JSON. Confirm with the user first."

case "$tool" in
  mcp__*__request_copilot_review) emit deny "$reason" ;;
  mcp__*__create_pull_request | mcp__*__update_pull_request)
    names=$(printf '%s' "$input" | jq -r '(.tool_input.reviewers // []) | if type == "array" then .[] else . end | tostring' 2>/dev/null) ||
      emit ask "Failed to parse the hook payload as JSON. Confirm with the user first."
    if printf '%s' "$names" | grep -iq 'copilot'; then
      emit deny "$reason"
    fi
    exit 0
    ;;
  Bash) ;;
  *) exit 0 ;;
esac

cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // empty' 2>/dev/null) ||
  emit ask "Failed to parse the hook payload as JSON. Confirm with the user first."

# Why: 規則をコマンドの文字列全体に当てると、別々のコマンドの語が組み合わさって誤る
# (gh pr create && grep -r copilot を止める、人間の指名と ls -r copilot を合わせて止める、など)。
# そこで、&&、||、;、&、改行でパイプラインに切ってから当てる。パイプ(|)では切らない。
# echo ... | gh api ... --input - のように、本文はパイプの前のコマンドから渡りうるからである。
# 行末の \ の継続は1行につなぎ、ヒアドキュメントの本文は << を含むパイプラインの後ろに、
# 区切りの文字(\037)を挟んで付ける。本文は copilot の名指しと requestReviews を探すのにだけ使い、
# コマンドの形やフラグとは照らさない(PR の本文やコミットメッセージに書いた grep -r copilot や
# gh api graphql などで止めないため)。本文のあとの ) で始まる行($(cat <<EOF ... EOF の次の
# )" --reviewer x など)は、同じコマンドの続きとして扱う。<<< はヒアドキュメントではない。
# 2>&1、&>、|& の & では切らない(リダイレクトであって、コマンドの区切りではない)。
segments=$(printf '%s\n' "$cmd" | awk '
  function out(s) { if (s != "") print s }
  {
    line = $0
    if (hd != "") {
      t = line; sub(/^\t+/, "", t)
      if (t == hd) { hd = ""; ended = 1 } else body = body " " line
      next
    }
    if (ended) {
      ended = 0
      if (line ~ /^[ \t]*\)/) {
        # つなぐ前に << の部分を除く。残すと、つないだ行でヒアドキュメントがもう一度始まる。
        sub(/<<-?[ \t]*["\047]?[A-Za-z_][A-Za-z_0-9]*["\047]?/, "", head)
        line = head line; carry = body
      } else out(head "\037" body)
      head = ""; body = ""
    }
    line = cont line; cont = ""
    if (line ~ /\\$/) { sub(/\\$/, "", line); cont = line " "; next }
    gsub(/<<</, "<", line)
    gsub(/&>/, ">", line); gsub(/>&/, ">", line); gsub(/<&/, "<", line); gsub(/\|&/, "|", line)
    n = split(line, parts, /&&|\|\||[;&]/)
    k = 0
    for (i = 1; i <= n; i++) if (k == 0 && parts[i] ~ /<</) k = i
    if (k > 0 && match(parts[k], /<<-?[ \t]*["\047]?[A-Za-z_][A-Za-z_0-9]*/)) {
      hd = substr(parts[k], RSTART, RLENGTH); sub(/^<<-?[ \t]*["\047]?/, "", hd)
    } else k = 0
    # Why: 前の本文(carry)は、コマンドの部分と分けて持つ。本文をコマンドの部分に混ぜると、本文の中の
    # <<EOF でヒアドキュメントが始まったり、そのあとにつないだフラグが本文の側に回ったりする。
    for (i = 1; i <= n; i++) {
      if (i == k) { head = parts[i]; body = (i == 1) ? carry : "" }
      else if (i == 1 && carry != "") out(parts[i] "\037" carry)
      else out(parts[i])
    }
    carry = ""
  }
  END {
    if (carry != "") cont = cont "\037" carry
    out(cont)
    if (head != "") out(head "\037" body)
  }')

S='[[:space:]]'
# gh と curl の前に来うるもの: 行頭、空白、$( や ( やバッククォート、引用符、パスの / など。
B='(^|[^A-Za-z0-9_.-])'
US=$(printf '\037')
C='[Cc][Oo][Pp][Ii][Ll][Oo][Tt]'

matches() {
  # $1: text, $2: ERE. フラグの大文字と小文字は区別する(curl の -d と -D、-f と -F は別のもの)。
  printf '%s\n' "$1" | grep -Eq -- "$2"
}

# Returns success if the single command $1 writes to requested_reviewers.
# メソッドを書いたなら POST だけを数え(読むだけ、DELETE、PR の本文の PATCH は数えない)、
# 書かないなら本文を渡すフラグで判断する。gh api は本文を渡すと POST になる。
# curl の -f(--fail)と -D は読むときにも使うので数えない。-sd のように束ねた短いフラグも数える。
writes_reviewers() {
  matches "$1" 'requested_reviewers' || return 1
  if matches "$1" "(^|$S)(-X|--request|--method)$S*=?$S*[\"']?[A-Za-z]"; then
    matches "$1" "$B(gh$S+api|curl)($S|\$)" &&
      matches "$1" "(^|$S)(-X|--request|--method)$S*=?$S*[\"']?[Pp][Oo][Ss][Tt]"
  elif matches "$1" "$B""gh$S+api($S|\$)"; then
    matches "$1" "(^|$S)(-[fF]|--field|--raw-field|--input)"
  elif matches "$1" "$B""curl($S|\$)"; then
    matches "$1" "(^|$S)(-[A-Za-z]*[dFT]|--data[a-z-]*|--json|--form[a-z-]*|--upload-file)"
  else
    return 1
  fi
}

# Returns success if the pipeline $1 requests a Copilot review.
# 次の3つの形のどれかで、copilot を名指ししているときだけ止める。
requests_review() {
  matches "$1" "$C" || return 1
  commands=$(printf '%s\n' "${1%%"$US"*}" | tr '|' '\n')
  while IFS= read -r one; do
    # 1. gh pr create/edit で、レビュアーの指定の値に copilot がある(gh と pr のあいだのフラグ、
    #    -dr のように束ねた短いフラグも見る)。
    if matches "$one" "$B""gh($S.*)?$S+pr$S+(create|edit)($S|\$)" &&
      matches "$one" "(--add-reviewer|--reviewer)$S*=?$S*[^[:space:]]*$C|(^|$S)-[A-Za-z]*r$S*=?$S*[^[:space:]]*$C"; then
      return 0
    fi
    # 2. gh api や curl で requested_reviewers に書き込み、copilot をパイプライン(本文を含む)で名指しする。
    writes_reviewers "$one" && return 0
  done <<EOF
$commands
EOF
  # 3. gh api graphql や curl で、GraphQL の requestReviews(requestReviewsByLogin を含む)を送る。
  matches "${1%%"$US"*}" "$B(gh$S+api$S+graphql|curl$S.*graphql)" && matches "$1" 'requestReviews'
}

while IFS= read -r pipeline; do
  if requests_review "$pipeline"; then
    emit deny "$reason"
  fi
done <<EOF
$segments
EOF

exit 0
