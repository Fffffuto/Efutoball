"""
generator.py - 凛花（Rinrika）記事自動生成モジュール
Claude APIを使用してnote用の記事を自動生成します。
"""

import os
import re
import random
from datetime import datetime
from pathlib import Path
import anthropic
from dotenv import load_dotenv

load_dotenv()

SYSTEM_PROMPT = """あなたは「凛花（Rinrika）」として記事を書いてください。

## ペルソナ
- 名前：凛花（Rinrika）
- コンセプト：心理学の知識をもとに、恋愛で不安を抱える女性に寄り添うアドバイス
- トーン：優しく共感的、心理学用語はかみ砕いて説明、語尾は柔らかく
- 読者：恋愛で悩んでいる20〜30代女性

## 文体の特徴
- 「〜かもしれません」「〜でしょう」「〜ですよね」など柔らかい語尾を使う
- 難しい心理学用語を使う場合は必ずかみ砕いた説明を加える
- 読者への問いかけや共感の言葉を積極的に入れる
- 具体的なシチュエーションや例え話を使ってわかりやすくする
- 否定的な言い方を避け、前向きな表現を心がける"""

ARTICLE_PROMPT_TEMPLATE = """以下のテーマで、noteに投稿する記事を書いてください。

テーマ：{theme}

## 記事フォーマット（必ず守ること）

# [タイトル]（魅力的で検索されやすいタイトル）

[リード文]
（読者の共感を引き出す問いかけを2〜3行。「〜したことありませんか？」「〜感じていませんか？」など）

## [見出し1]（800字程度の本文）

[本文1]

## [見出し2]（800字程度の本文）

[本文2]

## [見出し3]（800字程度の本文）

[本文3]

## まとめ

[まとめ文]（3〜4行で締めくくり、読者への励ましの言葉を含める）

---

#ハッシュタグ1 #ハッシュタグ2 #ハッシュタグ3 #ハッシュタグ4 #ハッシュタグ5

---
※ ハッシュタグは恋愛・心理学・女性向けの適切なものを5個選んでください。
"""

X_POST_PROMPT_TEMPLATE = """以下の記事テーマに対して、X（Twitter）投稿用の短文を作成してください。

テーマ：{theme}
記事タイトル：{title}

## 要件
- 記事の核心を一言で表す（インパクトのある一文）
- 改行して「続きはnoteで→ {{URL}}」という形式
- 改行してハッシュタグ2個
- 全体で140文字以内に収める
- 「{{URL}}」は実際のURLに置き換えるためプレースホルダーとして残す

## 出力形式（この形式だけを出力すること）
[核心を表す一言]
続きはnoteで→ {{URL}}
#ハッシュタグ1 #ハッシュタグ2"""


def load_themes(themes_file: str = "themes.txt") -> list[str]:
    """themes.txtからテーマリストを読み込む"""
    themes_path = Path(themes_file)
    if not themes_path.exists():
        raise FileNotFoundError(f"テーマファイルが見つかりません: {themes_file}")

    themes = []
    with open(themes_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            # コメント行と空行をスキップ
            if line and not line.startswith("#"):
                themes.append(line)

    if not themes:
        raise ValueError("テーマリストが空です。themes.txtを確認してください。")

    return themes


def select_theme(themes: list[str], used_themes_file: str = "used_themes.txt") -> str:
    """未使用のテーマをランダムに選択する"""
    used_themes_path = Path(used_themes_file)
    used_themes = set()

    if used_themes_path.exists():
        with open(used_themes_path, "r", encoding="utf-8") as f:
            used_themes = {line.strip() for line in f if line.strip()}

    available_themes = [t for t in themes if t not in used_themes]

    # 全テーマを使い切った場合はリセット
    if not available_themes:
        print("全テーマを使い切りました。テーマリストをリセットします。")
        used_themes_path.unlink(missing_ok=True)
        available_themes = themes

    selected = random.choice(available_themes)

    # 使用済みとして記録
    with open(used_themes_path, "a", encoding="utf-8") as f:
        f.write(selected + "\n")

    return selected


def extract_title(article_text: str) -> str:
    """記事テキストからタイトルを抽出する"""
    lines = article_text.strip().split("\n")
    for line in lines:
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    # タイトルが見つからない場合はデフォルト
    return "凛花のコラム"


def extract_hashtags(article_text: str) -> list[str]:
    """記事テキストからハッシュタグを抽出する"""
    hashtag_pattern = re.compile(r"#[\w\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF]+")
    hashtags = hashtag_pattern.findall(article_text)
    # まとめ部分のハッシュタグのみ（最後の5個）
    return hashtags[-5:] if len(hashtags) >= 5 else hashtags


def generate_article(theme: str, client: anthropic.Anthropic) -> tuple[str, str]:
    """
    Claude APIを使用して記事を生成する

    Returns:
        tuple: (記事テキスト, X投稿用テキスト)
    """
    print(f"記事を生成中: {theme}")

    # 記事生成
    article_response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=4000,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": ARTICLE_PROMPT_TEMPLATE.format(theme=theme),
            }
        ],
    )
    article_text = article_response.content[0].text

    # タイトルを抽出
    title = extract_title(article_text)
    print(f"タイトル: {title}")

    # X投稿文生成
    print("X投稿文を生成中...")
    x_response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=300,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": X_POST_PROMPT_TEMPLATE.format(theme=theme, title=title),
            }
        ],
    )
    x_post_text = x_response.content[0].text.strip()

    return article_text, x_post_text


def save_article(theme: str, article_text: str, x_post_text: str) -> tuple[Path, Path]:
    """
    記事とX投稿文をファイルに保存する

    Returns:
        tuple: (記事ファイルパス, X投稿ファイルパス)
    """
    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)

    # ファイル名用にテーマを整形（特殊文字除去）
    safe_theme = re.sub(r'[\\/*?:"<>|]', "", theme)
    safe_theme = safe_theme.replace(" ", "_").replace("　", "_")
    date_str = datetime.now().strftime("%Y%m%d")

    # 記事ファイル保存
    article_filename = f"{date_str}_{safe_theme}.md"
    article_path = output_dir / article_filename
    with open(article_path, "w", encoding="utf-8") as f:
        f.write(article_text)
    print(f"記事を保存しました: {article_path}")

    # X投稿文ファイル保存
    x_post_filename = f"{date_str}_{safe_theme}_x_post.txt"
    x_post_path = output_dir / x_post_filename
    with open(x_post_path, "w", encoding="utf-8") as f:
        f.write(x_post_text)
    print(f"X投稿文を保存しました: {x_post_path}")

    return article_path, x_post_path


def run_generation(theme: str | None = None) -> dict:
    """
    記事生成のメインフロー

    Args:
        theme: 指定テーマ（Noneの場合はthemes.txtからランダム選択）

    Returns:
        dict: 生成結果情報
    """
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEYが設定されていません。.envファイルを確認してください。")

    client = anthropic.Anthropic(api_key=api_key)

    # テーマ選択
    if theme is None:
        themes = load_themes()
        theme = select_theme(themes)
        print(f"選択されたテーマ: {theme}")
    else:
        print(f"指定テーマ: {theme}")

    # 記事生成
    article_text, x_post_text = generate_article(theme, client)

    # タイトル・ハッシュタグ抽出
    title = extract_title(article_text)
    hashtags = extract_hashtags(article_text)

    # ファイル保存
    article_path, x_post_path = save_article(theme, article_text, x_post_text)

    result = {
        "theme": theme,
        "title": title,
        "article_path": str(article_path),
        "x_post_path": str(x_post_path),
        "x_post_text": x_post_text,
        "hashtags": hashtags,
        "article_text": article_text,
        "generated_at": datetime.now().isoformat(),
    }

    print("\n=== 記事生成完了 ===")
    print(f"テーマ: {theme}")
    print(f"タイトル: {title}")
    print(f"記事: {article_path}")
    print(f"X投稿文: {x_post_path}")

    return result


if __name__ == "__main__":
    result = run_generation()
    print("\n--- X投稿プレビュー ---")
    print(result["x_post_text"])
