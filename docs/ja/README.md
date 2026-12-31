# ACG Hunter

中国語版ウィキペディアのアニメ記事は `--type anime` で優先できます。横断検索を最初のエラーまたは該当なしで停止するには `--fail-fast` を指定します。[バージョン 2.0.0](https://github.com/liumingkk/ACG-Hunter/releases/tag/v2.0.0) では Pixiv の AI 生成作品も検索対象です。除外するには `--exclude-ai` を指定します。アクセス制限を受けた場合は、`retry_after_seconds` に表示された秒数が経ってから再検索してください。ソースのルートで `python -B scripts/acceptance.py` を実行すると、通信せずに検査項目を確認できます。

Python 3.11 以上が必要です。プロジェクトのルートで `python -m pip install ".[mcp]"` を実行します。`acgh doctor` で環境を確認し、`acgh pixiv search manga 葬送のフリーレン --limit 3` で公開作品を検索できます。

`acgh mcp serve` は公開検索用です。`--personal` を付けると、接続先のクライアントから個人の視聴状況やブックマークも参照できます。認証情報は共有しないでください。動画と BT の実行環境は Windows x64 向けです。[中国語の操作ガイド](../zh-CN/guide.md)

`acgh config backup local.acgh-backup.json` で設定を保存します。`acgh config restore local.acgh-backup.json` で変更を確認し、復元するときは `--apply` を付けます。プロキシのアドレスは含まれます。認証情報は含まれません。[ライセンス](../../LICENSE) · [出典](../../compliance/PROVENANCE.md)
