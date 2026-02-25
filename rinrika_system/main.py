"""
main.py - 凛花（Rinrika）コンテンツ自動運用システム メイン実行ファイル

使用方法:
    python main.py generate             # 記事生成のみ
    python main.py generate --theme "テーマ名"  # テーマ指定で記事生成
    python main.py post-x               # 最新X投稿文を即時投稿
    python main.py post-note            # 最新記事をnoteに下書き保存
    python main.py full-run             # 生成→X予約→note下書きを一括実行
    python main.py collect              # 本日分メトリクスを収集
    python main.py report               # 週次レポートを表示
    python main.py schedule             # スケジューラー起動（デーモン動作）
"""

import os
import sys
import time
import json
import argparse
import schedule
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

from generator import run_generation
from poster_x import run_immediate_post, run_scheduled_post, get_pending_posts
from poster_note import run_note_post
from analyzer import run_daily_collection, run_weekly_report

load_dotenv()

# スケジュール設定
DAILY_POST_TIME = "08:00"   # 毎朝8時にX投稿
DAILY_COLLECT_TIME = "22:00"  # 毎晩22時にデータ収集
WEEKLY_REPORT_DAY = "monday"  # 月曜日に週次レポート
WEEKLY_REPORT_TIME = "09:00"  # 月曜朝9時にレポート出力


def cmd_generate(args: argparse.Namespace) -> dict:
    """記事生成コマンド"""
    print("\n" + "=" * 60)
    print("  凛花（Rinrika）記事生成システム")
    print("=" * 60 + "\n")

    theme = getattr(args, "theme", None)
    result = run_generation(theme=theme)

    print("\n生成完了!")
    return result


def cmd_post_x(args: argparse.Namespace) -> None:
    """X投稿コマンド（即時投稿）"""
    print("\n=== X投稿モード ===")

    # 未投稿のX投稿ファイルを検索
    pending = get_pending_posts()

    if not pending:
        print("投稿待ちのX投稿文が見つかりません。")
        print("先に 'python main.py generate' で記事を生成してください。")
        return

    # 最新の未投稿を選択
    latest = pending[-1]
    print(f"投稿ファイル: {latest['file']}")
    print(f"日付: {latest['date']}")
    print(f"\n投稿内容:\n{'-'*40}\n{latest['content']}\n{'-'*40}")

    # note URLを取得
    note_url = getattr(args, "note_url", "") or os.getenv("NOTE_URL_BASE", "")

    confirm = input("\nこの内容でXに投稿しますか？ (y/N): ").strip().lower()
    if confirm == "y":
        result = run_immediate_post(latest["content"], note_url)
        print(f"\n投稿完了: {result.get('url', 'N/A')}")
    else:
        print("投稿をキャンセルしました。")


def cmd_post_note(args: argparse.Namespace) -> None:
    """note投稿コマンド"""
    print("\n=== note投稿モード ===")

    article_path = getattr(args, "article", None)

    if not article_path:
        # 最新の記事ファイルを自動検索
        output_dir = Path("output")
        if not output_dir.exists():
            print("outputフォルダが見つかりません。先に記事を生成してください。")
            return

        md_files = sorted(output_dir.glob("*.md"), reverse=True)
        # X投稿ファイル(_x_post.txt対応の.mdを除外)
        article_files = [f for f in md_files if "_x_post" not in f.stem]

        if not article_files:
            print("記事ファイルが見つかりません。先に記事を生成してください。")
            return

        article_path = str(article_files[0])
        print(f"最新の記事ファイルを使用: {article_path}")

    headless = not getattr(args, "visible", False)
    result = run_note_post(article_path, headless=headless)

    if result.get("status") == "draft_saved":
        print(f"\nnote下書き保存完了: {result.get('note_url', 'N/A')}")
    else:
        print("\nnote投稿に問題が発生しました。ログを確認してください。")


def cmd_full_run(args: argparse.Namespace) -> None:
    """フルパイプライン実行（生成→X予約→note下書き）"""
    print("\n" + "=" * 60)
    print("  凛花（Rinrika）フルパイプライン実行")
    print("=" * 60 + "\n")

    # ステップ1: 記事生成
    print("【ステップ1】記事生成")
    theme = getattr(args, "theme", None)
    result = run_generation(theme=theme)

    article_path = result["article_path"]
    x_post_text = result["x_post_text"]
    title = result["title"]

    print(f"\n記事「{title}」の生成が完了しました。")

    # ステップ2: note下書き保存
    print("\n【ステップ2】note下書き保存")
    headless = not getattr(args, "visible", False)

    try:
        note_result = run_note_post(article_path, headless=headless)
        note_url = note_result.get("note_url", "")
        if note_url:
            print(f"note下書きURL: {note_url}")
    except Exception as e:
        print(f"note投稿スキップ（エラー: {e}）")
        note_url = os.getenv("NOTE_URL_BASE", "https://note.com/your_username")

    # ステップ3: X投稿スケジュール設定
    print(f"\n【ステップ3】X投稿を{DAILY_POST_TIME}にスケジュール")

    # X投稿文にnote URLを組み込む
    from poster_x import build_post_text, get_twitter_client
    final_x_post = build_post_text(x_post_text, note_url)

    print(f"\nX投稿プレビュー:\n{'-'*40}\n{final_x_post}\n{'-'*40}")
    print(f"文字数: {len(final_x_post)}文字")

    # 今すぐ投稿するか、スケジュール投稿するか確認
    choice = input(
        f"\n投稿方法を選択してください:\n"
        f"  1. 今すぐ投稿\n"
        f"  2. 明日朝{DAILY_POST_TIME}に投稿（スケジューラー起動が必要）\n"
        f"  3. スキップ\n"
        f"選択 (1/2/3): "
    ).strip()

    if choice == "1":
        try:
            x_client = get_twitter_client()
            from poster_x import post_to_x
            x_result = post_to_x(final_x_post, x_client)
            print(f"X投稿完了: {x_result.get('url', 'N/A')}")
        except Exception as e:
            print(f"X投稿エラー: {e}")
    elif choice == "2":
        # スケジュール情報をファイルに保存
        _save_scheduled_post(final_x_post, DAILY_POST_TIME)
        print(f"X投稿を{DAILY_POST_TIME}にスケジュールしました。")
        print("スケジューラーを起動するには: python main.py schedule")
    else:
        print("X投稿をスキップしました。")

    print("\n=== フルパイプライン完了 ===")
    print(f"記事: {article_path}")
    print(f"note: {note_url or '未設定'}")


def _save_scheduled_post(post_text: str, post_time: str) -> None:
    """スケジュール済み投稿をファイルに保存する"""
    schedule_path = Path("scheduled_posts.json")
    scheduled = []

    if schedule_path.exists():
        with open(schedule_path, "r", encoding="utf-8") as f:
            scheduled = json.load(f)

    scheduled.append({
        "post_text": post_text,
        "post_time": post_time,
        "scheduled_at": datetime.now().isoformat(),
        "status": "pending",
    })

    with open(schedule_path, "w", encoding="utf-8") as f:
        json.dump(scheduled, f, ensure_ascii=False, indent=2)


def cmd_collect(args: argparse.Namespace) -> None:
    """メトリクス収集コマンド"""
    run_daily_collection()


def cmd_report(args: argparse.Namespace) -> None:
    """週次レポートコマンド"""
    run_weekly_report()


def cmd_schedule(args: argparse.Namespace) -> None:
    """スケジューラーデーモンを起動する"""
    print("\n" + "=" * 60)
    print("  凛花（Rinrika）スケジューラー起動")
    print(f"  X投稿: 毎日 {DAILY_POST_TIME}")
    print(f"  データ収集: 毎日 {DAILY_COLLECT_TIME}")
    print(f"  週次レポート: 毎週月曜 {WEEKLY_REPORT_TIME}")
    print("  Ctrl+C で停止")
    print("=" * 60 + "\n")

    def _post_scheduled_tweets():
        """スケジュール済み投稿を実行する"""
        schedule_path = Path("scheduled_posts.json")
        if not schedule_path.exists():
            return

        with open(schedule_path, "r", encoding="utf-8") as f:
            scheduled = json.load(f)

        pending = [s for s in scheduled if s.get("status") == "pending"]
        if not pending:
            return

        for post in pending:
            try:
                from poster_x import get_twitter_client, post_to_x
                client = get_twitter_client()
                result = post_to_x(post["post_text"], client)
                post["status"] = "posted"
                post["tweet_id"] = result.get("tweet_id")
                post["posted_at"] = datetime.now().isoformat()
                print(f"スケジュール投稿完了: {result.get('url')}")
            except Exception as e:
                print(f"スケジュール投稿エラー: {e}")
                post["status"] = "error"
                post["error"] = str(e)

        with open(schedule_path, "w", encoding="utf-8") as f:
            json.dump(scheduled, f, ensure_ascii=False, indent=2)

    # スケジュール登録
    schedule.every().day.at(DAILY_POST_TIME).do(_post_scheduled_tweets)
    schedule.every().day.at(DAILY_COLLECT_TIME).do(run_daily_collection)
    getattr(schedule.every(), WEEKLY_REPORT_DAY).at(WEEKLY_REPORT_TIME).do(run_weekly_report)

    print(f"スケジューラーが起動しました。次回実行:")
    for job in schedule.jobs:
        print(f"  - {job}")

    try:
        while True:
            schedule.run_pending()
            time.sleep(30)
    except KeyboardInterrupt:
        print("\nスケジューラーを停止しました。")


def main():
    parser = argparse.ArgumentParser(
        description="凛花（Rinrika）コンテンツ自動運用システム",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
コマンド一覧:
  generate    記事を生成する
  post-x      Xに投稿する（即時）
  post-note   noteに下書き保存する
  full-run    生成→note下書き→X投稿を一括実行
  collect     本日分のエンゲージメントデータを収集
  report      週次レポートを表示
  schedule    スケジューラーを起動（デーモン動作）
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="実行するコマンド")

    # generate コマンド
    gen_parser = subparsers.add_parser("generate", help="記事を生成する")
    gen_parser.add_argument(
        "--theme", "-t",
        type=str,
        default=None,
        help="生成するテーマ（指定なしの場合はthemes.txtからランダム選択）",
    )

    # post-x コマンド
    postx_parser = subparsers.add_parser("post-x", help="Xに投稿する（即時）")
    postx_parser.add_argument(
        "--note-url",
        type=str,
        default="",
        help="note記事のURL",
    )

    # post-note コマンド
    postn_parser = subparsers.add_parser("post-note", help="noteに下書き保存する")
    postn_parser.add_argument(
        "--article", "-a",
        type=str,
        default=None,
        help="投稿する記事ファイルのパス（指定なしの場合は最新ファイルを使用）",
    )
    postn_parser.add_argument(
        "--visible",
        action="store_true",
        help="ブラウザを表示して実行（デバッグ用）",
    )

    # full-run コマンド
    full_parser = subparsers.add_parser(
        "full-run",
        help="生成→note下書き→X投稿を一括実行",
    )
    full_parser.add_argument(
        "--theme", "-t",
        type=str,
        default=None,
        help="生成するテーマ",
    )
    full_parser.add_argument(
        "--visible",
        action="store_true",
        help="noteブラウザを表示して実行（デバッグ用）",
    )

    # collect コマンド
    subparsers.add_parser("collect", help="本日分のメトリクスを収集")

    # report コマンド
    subparsers.add_parser("report", help="週次レポートを表示")

    # schedule コマンド
    subparsers.add_parser("schedule", help="スケジューラーを起動")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(0)

    commands = {
        "generate": cmd_generate,
        "post-x": cmd_post_x,
        "post-note": cmd_post_note,
        "full-run": cmd_full_run,
        "collect": cmd_collect,
        "report": cmd_report,
        "schedule": cmd_schedule,
    }

    handler = commands.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
