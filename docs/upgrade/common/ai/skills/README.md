# 推奨するスキル

エージェントに、決まった手順を毎回同じ形で踏ませるためのスキルの雛形である。

| スキル | 使う場面 |
| --- | --- |
| `slice` | スライスを始めるとき。計画の確認から、TDD、ミューテーション、PR、レビュー、進捗の更新まで |
| `acceptance` | スライスの完了時、フェイズの終わり、リリースの前。受け入れテストを走らせ、前の記録と比べる |
| `adversarial-review` | PR のレビュー、計画や ADR を確定する前 |
| `release` | フェイズの終わりの正式版と、pre-release |
| `session-handoff` | セッションの始まり、再開、終わり |
| `adr` | 設計の判断、レビューの提案をあえて採らないとき、過去の決定を変えるとき |
| `grill-me` | 計画や設計を確定する前に、厳しく問い詰めてほしいとき |

## 置き方

1. 各ディレクトリを、リポジトリの `.agents/skills/<名前>/` にコピーする。これを正とする(GitHub Copilot、Claude Code、Codex で共有する)。
2. Claude Code から呼べるよう、`.claude/skills/<名前>/SKILL.md` に、次の形の薄いポインタを置く。`description` は正のスキルと同じ文にする。

```markdown
---
name: <名前>
description: <正のスキルの description と同じ文>
---

`.agents/skills/<名前>/SKILL.md` に従う。GitHub Copilot、Claude Code、Codex が共有する正のスキルである。
```

3. スキルの中の `<...>` の箇所(検証コマンド、実行ファイルのパスなど)を、このリポジトリに合わせて埋める。検証コマンドは `AGENTS.md` の表を参照する形にし、スキルの中に書き写さない。
