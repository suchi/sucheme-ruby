# エージェント向けのファイルを整えるセッションへの指示

フェイズ0の最初の作業である。実装のコードには触れず、エージェント向けの指示と設定を、キットの雛形(`docs/upgrade/common/ai/`)に合わせて整える。このリポジトリに固有の情報は [ai-setup.md](ai-setup.md) にある。

## 始める前に(人間の作業)

1. キットを、このリポジトリの `docs/upgrade/` に置く(`common/` と `ruby/` の2つ)。キットの中身は書き換えない。直したい点は、このリポジトリの ADR か `AGENTS.md` に書く。
2. ブランチ `chore/ai-setup` を切る。キットの追加を、このブランチの最初のコミットにする。
3. 計画の担当のモデル(Opus、エフォート中)で、新しいセッションを始める。
4. 下の指示を、そのまま渡す。

## 渡す指示

```text
このリポジトリは Ruby で書いた Scheme 処理系である。docs/upgrade/ のキットに従って、R7RS-small に準拠する水準まで引き上げる。最初の作業として、AI エージェント向けの指示と設定のファイルを整える。実装のコードとテストには触れない。

読むもの(この順で):
- docs/upgrade/common/ai/README.md
- docs/upgrade/ruby/ai-setup.md
- docs/upgrade/common/ai/templates/、docs/upgrade/common/ai/hooks/、docs/upgrade/common/ai/skills/README.md
- docs/upgrade/common/process.md の「1. 計画と記録の置き場所」
- いまのエージェント向けのファイル(ai-setup.md に一覧がある)

手順:
1. 作業の前に、確認が要る点を洗い出し、推奨案をつけて一括で質問する。少なくとも、会話と文書の言語、いまの指示から残す規則と捨てる規則、セキュリティの設定を入れる範囲を含める。質問を作業の途中で小出しにしない。
2. 回答を受けて、次を作るか置き換える。
   - AGENTS.md(雛形の <...> を埋める。検証コマンドの表は、雛形の行と列(用途、コマンド、層、CI で実行)をそのまま保ち、ai-setup.md の案はコマンドの中身として使う。実際に走らせて確かめたコマンドだけを書き、まだ整っていないものは「フェイズ0で整える」と書く)
   - CLAUDE.md と .github/copilot-instructions.md(薄いポインタ)
   - .agents/skills/ のスキルと、.claude/skills/ のポインタ(skills/README.md の「置き方」に従う)
   - docs/handoff.md と docs/review/process-lessons.md(見出しだけの雛形)
   - docs/adr/README.md(ADR の一覧の表と、運用の規則。スキル adr が一覧に足す先)。既存の ADR があれば一覧に載せる
3. セキュリティの設定(.claude/settings.json、.claude/hooks/、.github/dependabot.yml)は、入れる前に差分を示して承認を得る。CI のワークフロー(.github/workflows/)の手直しは、このセッションではせず、フェイズ0の計画に入れる。
4. 古い指示から捨てた規則と、その理由を PR の本文に書く。リポジトリに固有の有用な知識は、捨てずに AGENTS.md か docs/handoff.md に移す。
5. ドラフトの PR を出す。本文に、作ったファイル、移した規則と捨てた規則、承認が要る点を書く。マージは人間がする。
```

## 終わったら

- PR をマージしたら、このセッションを閉じる。フェイズ0の計画は、新しいセッションで [plan-prompt.md](plan-prompt.md) から始める。
- 以後のセッションは、ここで整えた `AGENTS.md` とスキルを読んで動く。指示を変えたくなったら、プロンプトで補うのではなく、`AGENTS.md` を直す PR を出す。
