"""
poster_x.py - X（Twitter）自動投稿モジュール
Twitter API v2を使用してXに自動投稿します。
毎朝8時の予約投稿スケジューリング機能を含みます。
"""

import os
import time
import json
import schedule
from datetime import datetime, timedelta
from pathlib import Path
import tweepy
from dotenv import load_dotenv

load_dotenv()


def get_twitter_client() -> tweepy.Client:
    """Twitter API v2クライアントを初期化する"""
    api_key = os.getenv("X_API_KEY")
    api_secret = os.getenv("X_API_SECRET")
    access_token = os.getenv("X_ACCESS_TOKEN")
    access_token_secret = os.getenv("X_ACCESS_TOKEN_SECRET")
    bearer_token = os.getenv("X_BEARER_TOKEN")

    missing = []
    if not api_key:
        missing.append("X_API_KEY")
    if not api_secret:
        missing.append("X_API_SECRET")
    if not access_token:
        missing.append("X_ACCESS_TOKEN")
    if not access_token_secret:
        missing.append("X_ACCESS_TOKEN_SECRET")

    if missing:
        raise ValueError(
            f"X APIキーが設定されていません: {', '.join(missing)}\n"
            ".envファイルを確認してください。"
        )

    client = tweepy.Client(
        bearer_token=bearer_token,
        consumer_key=api_key,
        consumer_secret=api_secret,
        access_token=access_token,
        access_token_secret=access_token_secret,
        wait_on_rate_limit=True,
    )
    return client


def build_post_text(x_post_template: str, note_url: str) -> str:
    """
    X投稿テキストのURLプレースホルダーを実際のURLに置換する

    Args:
        x_post_template: {URL}プレースホルダーを含む投稿テンプレート
        note_url: 実際のnote記事URL

    Returns:
        完成したX投稿テキスト
    """
    return x_post_template.replace("{URL}", note_url)


def post_to_x(post_text: str, client: tweepy.Client | None = None) -> dict:
    """
    Xに投稿する

    Args:
        post_text: 投稿テキスト（140文字以内）
        client: Twitterクライアント（Noneの場合は新規作成）

    Returns:
        dict: 投稿結果情報
    """
    if client is None:
        client = get_twitter_client()

    # 文字数チェック
    if len(post_text) > 280:
        print(f"警告: 投稿テキストが{len(post_text)}文字あります（推奨140文字以内）")

    print(f"Xに投稿中...\n{'-'*40}\n{post_text}\n{'-'*40}")

    response = client.create_tweet(text=post_text)

    tweet_id = response.data["id"]
    result = {
        "tweet_id": tweet_id,
        "text": post_text,
        "posted_at": datetime.now().isoformat(),
        "url": f"https://x.com/i/web/status/{tweet_id}",
    }

    print(f"投稿完了! Tweet ID: {tweet_id}")
    print(f"URL: {result['url']}")

    # 投稿履歴を保存
    _save_post_history(result)

    return result


def _save_post_history(post_result: dict, history_file: str = "x_post_history.json") -> None:
    """X投稿履歴をJSONファイルに保存する"""
    history_path = Path(history_file)
    history = []

    if history_path.exists():
        with open(history_path, "r", encoding="utf-8") as f:
            history = json.load(f)

    history.append(post_result)

    with open(history_path, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def schedule_post(post_text: str, post_time: str = "08:00") -> None:
    """
    指定時刻にX投稿をスケジュールする

    Args:
        post_text: 投稿テキスト
        post_time: 投稿時刻（HH:MM形式、デフォルト08:00）
    """
    client = get_twitter_client()

    def _do_post():
        try:
            post_to_x(post_text, client)
            print(f"スケジュール投稿完了: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        except Exception as e:
            print(f"スケジュール投稿エラー: {e}")

    schedule.every().day.at(post_time).do(_do_post)
    print(f"X投稿を毎朝{post_time}にスケジュールしました。")
    print("Ctrl+Cで停止できます。")

    while True:
        schedule.run_pending()
        time.sleep(60)


def run_immediate_post(post_text: str, note_url: str = "") -> dict:
    """
    即時投稿を実行する

    Args:
        post_text: 投稿テンプレートテキスト（{URL}プレースホルダー含む）
        note_url: note記事URL

    Returns:
        dict: 投稿結果
    """
    if note_url:
        post_text = build_post_text(post_text, note_url)
    elif "{URL}" in post_text:
        # URLが未設定の場合はプレースホルダーをそのまま残す
        print("警告: note URLが設定されていません。{URL}プレースホルダーが残ります。")

    client = get_twitter_client()
    return post_to_x(post_text, client)


def run_scheduled_post(
    post_text: str,
    note_url: str = "",
    post_time: str = "08:00",
) -> None:
    """
    スケジュール投稿を設定して実行ループに入る

    Args:
        post_text: 投稿テンプレートテキスト
        note_url: note記事URL
        post_time: 投稿時刻（HH:MM形式）
    """
    if note_url:
        post_text = build_post_text(post_text, note_url)

    schedule_post(post_text, post_time)


def get_pending_posts(output_dir: str = "output") -> list[dict]:
    """
    output/フォルダ内の未投稿X投稿ファイルを取得する

    Returns:
        list: 未投稿の投稿情報リスト
    """
    output_path = Path(output_dir)
    if not output_path.exists():
        return []

    # 投稿済みIDを読み込む
    history_path = Path("x_post_history.json")
    posted_files = set()
    if history_path.exists():
        with open(history_path, "r", encoding="utf-8") as f:
            history = json.load(f)
            posted_files = {h.get("source_file", "") for h in history}

    pending = []
    for x_file in sorted(output_path.glob("*_x_post.txt")):
        if str(x_file) not in posted_files:
            with open(x_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
            pending.append({
                "file": str(x_file),
                "content": content,
                "date": x_file.stem[:8],
            })

    return pending


if __name__ == "__main__":
    # テスト用：即時投稿
    test_text = "既読スルーされても大丈夫。相手の沈黙には心理的な理由があるんです。\n続きはnoteで→ https://note.com/example\n#恋愛 #心理学"
    print("=== X投稿テスト ===")
    print("投稿テキスト:")
    print(test_text)
    print(f"\n文字数: {len(test_text)}文字")

    # 実際に投稿する場合はコメントアウトを外す
    # result = run_immediate_post(test_text)
    # print(f"投稿完了: {result}")
