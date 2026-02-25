"""
analyzer.py - 反応データ収集・分析モジュール
X APIでエンゲージメントデータを取得し、results.csvに保存します。
週次でTOP3テーマをターミナルに出力します。
"""

import os
import json
import csv
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd
import tweepy
from dotenv import load_dotenv

load_dotenv()

RESULTS_CSV = "results.csv"
CSV_COLUMNS = [
    "date",
    "theme",
    "title",
    "x_tweet_id",
    "x_likes",
    "x_retweets",
    "x_impressions",
    "x_replies",
    "note_url",
    "note_views",
    "note_likes",
    "article_path",
    "collected_at",
]


def get_twitter_client() -> tweepy.Client:
    """Twitter API v2クライアントを初期化する"""
    bearer_token = os.getenv("X_BEARER_TOKEN")
    api_key = os.getenv("X_API_KEY")
    api_secret = os.getenv("X_API_SECRET")
    access_token = os.getenv("X_ACCESS_TOKEN")
    access_token_secret = os.getenv("X_ACCESS_TOKEN_SECRET")

    if not bearer_token:
        raise ValueError("X_BEARER_TOKENが設定されていません。")

    return tweepy.Client(
        bearer_token=bearer_token,
        consumer_key=api_key,
        consumer_secret=api_secret,
        access_token=access_token,
        access_token_secret=access_token_secret,
        wait_on_rate_limit=True,
    )


def ensure_csv_exists() -> None:
    """results.csvが存在しない場合は作成する"""
    csv_path = Path(RESULTS_CSV)
    if not csv_path.exists():
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
            writer.writeheader()
        print(f"results.csvを作成しました: {csv_path}")


def fetch_tweet_metrics(tweet_id: str, client: tweepy.Client) -> dict:
    """
    X APIから特定ツイートのメトリクスを取得する

    Args:
        tweet_id: ツイートID
        client: Twitter APIクライアント

    Returns:
        dict: {likes, retweets, impressions, replies}
    """
    try:
        response = client.get_tweet(
            tweet_id,
            tweet_fields=["public_metrics", "non_public_metrics", "organic_metrics"],
        )

        if response.data is None:
            print(f"ツイートが見つかりません: {tweet_id}")
            return {"likes": 0, "retweets": 0, "impressions": 0, "replies": 0}

        metrics = {}

        # public_metrics（誰でも取得可能）
        if hasattr(response.data, "public_metrics") and response.data.public_metrics:
            pub = response.data.public_metrics
            metrics["likes"] = pub.get("like_count", 0)
            metrics["retweets"] = pub.get("retweet_count", 0)
            metrics["replies"] = pub.get("reply_count", 0)

        # organic_metrics（自分のツイートのみ、インプレッション含む）
        if hasattr(response.data, "organic_metrics") and response.data.organic_metrics:
            org = response.data.organic_metrics
            metrics["impressions"] = org.get("impression_count", 0)
            # organic_metricsのいいね・RTが優先
            metrics["likes"] = org.get("like_count", metrics.get("likes", 0))
            metrics["retweets"] = org.get("retweet_count", metrics.get("retweets", 0))
        else:
            metrics.setdefault("impressions", 0)

        return metrics

    except Exception as e:
        print(f"ツイートメトリクス取得エラー (ID: {tweet_id}): {e}")
        return {"likes": 0, "retweets": 0, "impressions": 0, "replies": 0}


def fetch_note_views(note_url: str) -> dict:
    """
    note記事のビュー数を取得する
    ※ note公式APIは非公開のため、スクレイピングまたは手動入力が必要

    Args:
        note_url: note記事のURL

    Returns:
        dict: {views, likes}
    """
    # note公式APIが利用できない場合はダミーデータを返す
    # 実際にはSeleniumなどで取得する必要があります
    print(f"注意: note viewsは手動確認が必要です: {note_url}")
    return {"views": 0, "likes": 0}


def collect_daily_metrics(date: datetime | None = None) -> list[dict]:
    """
    指定日のX投稿メトリクスを収集してCSVに追記する

    Args:
        date: 収集対象日（Noneの場合は今日）

    Returns:
        list: 収集したメトリクスのリスト
    """
    if date is None:
        date = datetime.now()

    ensure_csv_exists()

    # X投稿履歴を読み込む
    history_path = Path("x_post_history.json")
    if not history_path.exists():
        print("X投稿履歴が見つかりません。先にX投稿を行ってください。")
        return []

    with open(history_path, "r", encoding="utf-8") as f:
        x_history = json.load(f)

    if not x_history:
        print("X投稿履歴が空です。")
        return []

    # note投稿履歴を読み込む
    note_history_path = Path("note_post_history.json")
    note_history = {}
    if note_history_path.exists():
        with open(note_history_path, "r", encoding="utf-8") as f:
            note_data = json.load(f)
            # タイトルをキーにしたディクショナリに変換
            note_history = {item.get("title", ""): item for item in note_data}

    client = get_twitter_client()
    collected_records = []

    date_str = date.strftime("%Y%m%d")

    for post in x_history:
        # 投稿日のフィルタリング
        posted_at = post.get("posted_at", "")
        if not posted_at.startswith(date.strftime("%Y-%m-%d")):
            continue

        tweet_id = post.get("tweet_id", "")
        if not tweet_id:
            continue

        print(f"メトリクス収集中: Tweet ID {tweet_id}")
        metrics = fetch_tweet_metrics(tweet_id, client)

        # 対応するnote記事情報を取得
        title = post.get("title", "")
        theme = post.get("theme", "")
        note_url = post.get("note_url", "")
        note_metrics = {"views": 0, "likes": 0}

        if note_url:
            note_metrics = fetch_note_views(note_url)
        elif title in note_history:
            note_info = note_history[title]
            note_url = note_info.get("note_url", "")
            if note_url:
                note_metrics = fetch_note_views(note_url)

        record = {
            "date": date.strftime("%Y-%m-%d"),
            "theme": theme,
            "title": title,
            "x_tweet_id": tweet_id,
            "x_likes": metrics.get("likes", 0),
            "x_retweets": metrics.get("retweets", 0),
            "x_impressions": metrics.get("impressions", 0),
            "x_replies": metrics.get("replies", 0),
            "note_url": note_url,
            "note_views": note_metrics.get("views", 0),
            "note_likes": note_metrics.get("likes", 0),
            "article_path": post.get("source_file", ""),
            "collected_at": datetime.now().isoformat(),
        }
        collected_records.append(record)

    if collected_records:
        _append_to_csv(collected_records)
        print(f"{len(collected_records)}件のメトリクスをresults.csvに追記しました。")
    else:
        print(f"{date.strftime('%Y-%m-%d')}のX投稿データが見つかりませんでした。")

    return collected_records


def _append_to_csv(records: list[dict]) -> None:
    """results.csvにレコードを追記する"""
    csv_path = Path(RESULTS_CSV)

    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        for record in records:
            # CSVカラムに存在しないキーを除外
            filtered = {k: record.get(k, "") for k in CSV_COLUMNS}
            writer.writerow(filtered)


def update_note_metrics(note_url: str, views: int, likes: int) -> None:
    """
    note記事の閲覧数・いいね数を手動で更新する

    Args:
        note_url: note記事URL
        views: 閲覧数
        likes: いいね数
    """
    csv_path = Path(RESULTS_CSV)
    if not csv_path.exists():
        print("results.csvが存在しません。")
        return

    df = pd.read_csv(csv_path, encoding="utf-8")
    mask = df["note_url"] == note_url
    if mask.any():
        df.loc[mask, "note_views"] = views
        df.loc[mask, "note_likes"] = likes
        df.to_csv(csv_path, index=False, encoding="utf-8")
        print(f"note記事メトリクスを更新しました: {note_url}")
    else:
        print(f"該当するnote URLが見つかりません: {note_url}")


def analyze_weekly_top3(weeks_back: int = 1) -> list[dict]:
    """
    過去N週間のデータを分析し、反応が良かったテーマTOP3を返す

    Args:
        weeks_back: 遡る週数（デフォルト1）

    Returns:
        list: TOP3テーマ情報のリスト
    """
    csv_path = Path(RESULTS_CSV)
    if not csv_path.exists():
        print("results.csvが存在しません。データ収集を先に行ってください。")
        return []

    df = pd.read_csv(csv_path, encoding="utf-8")
    if df.empty:
        print("データが存在しません。")
        return []

    # 日付フィルタリング
    df["date"] = pd.to_datetime(df["date"])
    cutoff_date = datetime.now() - timedelta(weeks=weeks_back)
    df_filtered = df[df["date"] >= cutoff_date].copy()

    if df_filtered.empty:
        print(f"過去{weeks_back}週間のデータがありません。全期間のデータを使用します。")
        df_filtered = df.copy()

    # エンゲージメントスコア計算
    # いいね × 3 + リポスト × 5 + 返信 × 2 + インプレッション × 0.1 + noteビュー × 0.5
    df_filtered["engagement_score"] = (
        df_filtered["x_likes"].fillna(0) * 3
        + df_filtered["x_retweets"].fillna(0) * 5
        + df_filtered["x_replies"].fillna(0) * 2
        + df_filtered["x_impressions"].fillna(0) * 0.1
        + df_filtered["note_views"].fillna(0) * 0.5
    )

    # テーマ別集計
    theme_stats = (
        df_filtered.groupby("theme")
        .agg(
            total_score=("engagement_score", "sum"),
            avg_likes=("x_likes", "mean"),
            avg_retweets=("x_retweets", "mean"),
            avg_impressions=("x_impressions", "mean"),
            avg_note_views=("note_views", "mean"),
            post_count=("theme", "count"),
            titles=("title", lambda x: list(x)),
        )
        .reset_index()
    )

    # スコアでソートしてTOP3取得
    top3 = theme_stats.nlargest(3, "total_score").to_dict("records")

    return top3


def print_weekly_report(weeks_back: int = 1) -> None:
    """
    週次レポートをターミナルに出力する

    Args:
        weeks_back: 遡る週数
    """
    print("\n" + "=" * 60)
    print(f"   凛花（Rinrika）週次分析レポート")
    print(f"   集計期間: 過去{weeks_back}週間")
    print(f"   生成日時: {datetime.now().strftime('%Y年%m月%d日 %H:%M')}")
    print("=" * 60)

    top3 = analyze_weekly_top3(weeks_back)

    if not top3:
        print("分析するデータがありません。")
        return

    print("\n【反応が良かったテーマ TOP3】\n")

    medals = ["1位", "2位", "3位"]
    for i, item in enumerate(top3):
        print(f"  {medals[i]}: {item['theme']}")
        print(f"       エンゲージメントスコア: {item['total_score']:.1f}")
        print(f"       平均いいね: {item['avg_likes']:.1f} | "
              f"平均RT: {item['avg_retweets']:.1f} | "
              f"平均インプレ: {item['avg_impressions']:.0f}")
        print(f"       平均noteビュー: {item['avg_note_views']:.0f} | "
              f"投稿数: {int(item['post_count'])}")
        if item.get("titles"):
            print(f"       記事タイトル: {item['titles'][0]}")
        print()

    print("-" * 60)
    print("\n【次回コンテンツへの示唆】")
    if top3:
        top_theme = top3[0]["theme"]
        print(f"  → 「{top_theme}」に関連したテーマが好評です。")
        print("  → 類似テーマや深掘り記事の投稿を検討してみてください。")
    print("\n" + "=" * 60 + "\n")


def run_daily_collection() -> None:
    """日次メトリクス収集のメインフロー"""
    print(f"\n=== 日次データ収集開始: {datetime.now().strftime('%Y-%m-%d %H:%M')} ===")
    records = collect_daily_metrics()
    print(f"=== 日次データ収集完了: {len(records)}件 ===\n")


def run_weekly_report() -> None:
    """週次レポート出力のメインフロー"""
    print_weekly_report(weeks_back=1)


def get_all_stats() -> pd.DataFrame | None:
    """全期間の統計データを返す"""
    csv_path = Path(RESULTS_CSV)
    if not csv_path.exists():
        return None

    df = pd.read_csv(csv_path, encoding="utf-8")
    if df.empty:
        return None

    df["date"] = pd.to_datetime(df["date"])
    return df


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "report":
        run_weekly_report()
    elif len(sys.argv) > 1 and sys.argv[1] == "collect":
        run_daily_collection()
    else:
        print("使用方法:")
        print("  python analyzer.py collect  # 本日分データ収集")
        print("  python analyzer.py report   # 週次レポート表示")
