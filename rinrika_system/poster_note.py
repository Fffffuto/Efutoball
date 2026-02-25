"""
poster_note.py - note自動投稿モジュール
Seleniumを使用してnote.comに記事を自動投稿（下書き保存）します。
公開は手動で行うことを前提とした設計です。
"""

import os
import time
import json
import re
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    from selenium.common.exceptions import TimeoutException, NoSuchElementException
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False

load_dotenv()

NOTE_URL = "https://note.com"
NOTE_LOGIN_URL = "https://note.com/login"
NOTE_NEW_POST_URL = "https://note.com/notes/new"

# Seleniumの待機タイムアウト（秒）
WAIT_TIMEOUT = 20
# 操作間の待機時間（秒）- サーバー負荷軽減のため
ACTION_DELAY = 1.5


def _check_selenium() -> None:
    """Seleniumが利用可能か確認する"""
    if not SELENIUM_AVAILABLE:
        raise ImportError(
            "Seleniumがインストールされていません。\n"
            "pip install selenium を実行してください。"
        )


def create_driver(headless: bool = True) -> "webdriver.Chrome":
    """
    Chromeドライバーを初期化する

    Args:
        headless: ヘッドレスモードで実行するか（デフォルトTrue）

    Returns:
        Chrome WebDriverインスタンス
    """
    _check_selenium()

    options = Options()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    # ユーザーエージェントを通常のブラウザに偽装
    options.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    driver = webdriver.Chrome(options=options)
    driver.execute_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )
    return driver


def login_to_note(driver: "webdriver.Chrome") -> bool:
    """
    note.comにログインする

    Args:
        driver: Chrome WebDriverインスタンス

    Returns:
        bool: ログイン成功かどうか
    """
    email = os.getenv("NOTE_EMAIL")
    password = os.getenv("NOTE_PASSWORD")

    if not email or not password:
        raise ValueError(
            "NOTE_EMAILとNOTE_PASSWORDが設定されていません。"
            ".envファイルを確認してください。"
        )

    print("noteにログイン中...")
    driver.get(NOTE_LOGIN_URL)
    time.sleep(ACTION_DELAY)

    wait = WebDriverWait(driver, WAIT_TIMEOUT)

    try:
        # メールアドレス入力
        email_input = wait.until(
            EC.presence_of_element_located((By.NAME, "email"))
        )
        email_input.clear()
        email_input.send_keys(email)
        time.sleep(ACTION_DELAY * 0.5)

        # パスワード入力
        password_input = driver.find_element(By.NAME, "password")
        password_input.clear()
        password_input.send_keys(password)
        time.sleep(ACTION_DELAY * 0.5)

        # ログインボタンクリック
        login_button = driver.find_element(
            By.XPATH,
            "//button[@type='submit'] | //input[@type='submit']"
        )
        login_button.click()
        time.sleep(ACTION_DELAY * 2)

        # ログイン成功確認（URLまたは要素で判定）
        if "login" not in driver.current_url:
            print("ログイン成功!")
            return True
        else:
            print("ログインに失敗した可能性があります。URLを確認してください。")
            print(f"現在のURL: {driver.current_url}")
            return False

    except TimeoutException:
        print("ログインフォームが見つかりませんでした。")
        return False


def parse_markdown_to_sections(markdown_text: str) -> dict:
    """
    Markdownテキストをnote投稿用のセクションに分解する

    Returns:
        dict: {title, lead, sections: [{heading, body}], summary, hashtags}
    """
    lines = markdown_text.strip().split("\n")
    result = {
        "title": "",
        "lead": "",
        "sections": [],
        "summary": "",
        "hashtags": [],
        "full_text": markdown_text,
    }

    current_section = None
    current_body = []
    in_summary = False
    in_lead = True  # タイトルの次から見出し前まではリード文

    for line in lines:
        # H1タイトル
        if line.startswith("# ") and not result["title"]:
            result["title"] = line[2:].strip()
            in_lead = True
            continue

        # H2見出し
        if line.startswith("## "):
            heading = line[3:].strip()

            # 前のセクションを保存
            if current_section is not None:
                current_section["body"] = "\n".join(current_body).strip()
                result["sections"].append(current_section)
            elif in_lead and current_body:
                result["lead"] = "\n".join(current_body).strip()

            current_body = []
            in_lead = False

            if heading == "まとめ":
                in_summary = True
                current_section = None
            else:
                in_summary = False
                current_section = {"heading": heading, "body": ""}
            continue

        # ハッシュタグ行
        if line.strip().startswith("#") and "# " not in line[:3]:
            hashtags = re.findall(r"#[\w\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF]+", line)
            result["hashtags"].extend(hashtags)
            continue

        # 区切り線
        if line.strip() == "---":
            continue

        # まとめセクションの本文
        if in_summary:
            if line.strip():
                current_body.append(line)
            continue

        # 通常の本文
        current_body.append(line)

    # 最後のセクション処理
    if in_summary and current_body:
        result["summary"] = "\n".join(current_body).strip()
    elif current_section is not None:
        current_section["body"] = "\n".join(current_body).strip()
        result["sections"].append(current_section)

    return result


def post_to_note(
    article_path: str,
    driver: "webdriver.Chrome | None" = None,
    headless: bool = True,
) -> dict:
    """
    noteに記事を投稿（下書き保存）する

    Args:
        article_path: Markdownファイルのパス
        driver: WebDriverインスタンス（Noneの場合は新規作成）
        headless: ヘッドレスモードで実行するか

    Returns:
        dict: 投稿結果情報
    """
    _check_selenium()

    # Markdownファイル読み込み
    article_path = Path(article_path)
    if not article_path.exists():
        raise FileNotFoundError(f"記事ファイルが見つかりません: {article_path}")

    with open(article_path, "r", encoding="utf-8") as f:
        markdown_text = f.read()

    sections = parse_markdown_to_sections(markdown_text)
    print(f"投稿準備: {sections['title']}")

    # WebDriver初期化
    own_driver = driver is None
    if own_driver:
        driver = create_driver(headless=headless)

    result = {
        "title": sections["title"],
        "article_path": str(article_path),
        "posted_at": None,
        "note_url": None,
        "status": "failed",
    }

    try:
        # ログイン
        if not login_to_note(driver):
            raise RuntimeError("noteへのログインに失敗しました。")

        # 新規記事作成ページへ移動
        print("新規記事作成ページに移動中...")
        driver.get(NOTE_NEW_POST_URL)
        time.sleep(ACTION_DELAY * 2)

        wait = WebDriverWait(driver, WAIT_TIMEOUT)

        # タイトル入力
        print("タイトルを入力中...")
        try:
            title_input = wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, "//textarea[@placeholder='記事タイトル'] | //h1[@contenteditable]")
                )
            )
            title_input.click()
            title_input.clear()
            title_input.send_keys(sections["title"])
            time.sleep(ACTION_DELAY)
        except TimeoutException:
            print("タイトル入力欄が見つかりませんでした。XPathを確認してください。")

        # 本文エリアをクリックしてフォーカス
        print("本文を入力中...")
        try:
            body_area = wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, "//div[@contenteditable='true' and @data-placeholder]")
                )
            )
            body_area.click()
            time.sleep(ACTION_DELAY * 0.5)

            # 全文をMarkdownとして貼り付け（シンプルなアプローチ）
            # タイトル行を除いた本文部分
            body_text = "\n".join(markdown_text.split("\n")[1:]).strip()

            # クリップボード経由でペースト（長文対応）
            driver.execute_script(
                """
                const element = arguments[0];
                element.focus();
                document.execCommand('selectAll');
                document.execCommand('delete');
                """,
                body_area,
            )

            # 段落ごとに入力
            paragraphs = body_text.split("\n\n")
            for i, para in enumerate(paragraphs):
                if para.strip():
                    body_area.send_keys(para.strip())
                    if i < len(paragraphs) - 1:
                        body_area.send_keys(Keys.RETURN)
                        body_area.send_keys(Keys.RETURN)
                    time.sleep(0.1)

        except TimeoutException:
            print("本文入力エリアが見つかりませんでした。")

        time.sleep(ACTION_DELAY)

        # 下書き保存ボタンをクリック
        print("下書き保存中...")
        try:
            draft_button = wait.until(
                EC.element_to_be_clickable(
                    (By.XPATH,
                     "//button[contains(text(), '下書き保存')] | "
                     "//button[contains(@class, 'draft')]")
                )
            )
            draft_button.click()
            time.sleep(ACTION_DELAY * 2)

            # 保存後のURLを取得
            current_url = driver.current_url
            result["note_url"] = current_url
            result["status"] = "draft_saved"
            result["posted_at"] = datetime.now().isoformat()

            print(f"下書き保存完了!")
            print(f"URL: {current_url}")

        except TimeoutException:
            print("下書き保存ボタンが見つかりませんでした。")
            # スクリーンショットで状態確認
            screenshot_path = f"note_error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            driver.save_screenshot(screenshot_path)
            print(f"スクリーンショット保存: {screenshot_path}")

        # 投稿履歴を保存
        _save_note_history(result)
        return result

    except Exception as e:
        print(f"noteへの投稿中にエラーが発生しました: {e}")
        result["error"] = str(e)
        return result

    finally:
        if own_driver:
            driver.quit()


def _save_note_history(
    post_result: dict,
    history_file: str = "note_post_history.json",
) -> None:
    """note投稿履歴をJSONファイルに保存する"""
    history_path = Path(history_file)
    history = []

    if history_path.exists():
        with open(history_path, "r", encoding="utf-8") as f:
            history = json.load(f)

    history.append(post_result)

    with open(history_path, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def run_note_post(article_path: str, headless: bool = True) -> dict:
    """
    noteへの投稿フローを実行する

    Args:
        article_path: 記事Markdownファイルのパス
        headless: ヘッドレスモードで実行するか

    Returns:
        dict: 投稿結果
    """
    print(f"\n=== note投稿開始 ===")
    result = post_to_note(article_path, headless=headless)

    if result["status"] == "draft_saved":
        print("\n=== note下書き保存完了 ===")
        print(f"タイトル: {result['title']}")
        print(f"URL: {result.get('note_url', 'N/A')}")
        print("※ 公開は手動で行ってください。")
    else:
        print("\n=== note投稿に問題が発生しました ===")
        print(f"ステータス: {result['status']}")
        if "error" in result:
            print(f"エラー: {result['error']}")

    return result


if __name__ == "__main__":
    # テスト用
    import sys
    if len(sys.argv) > 1:
        article_file = sys.argv[1]
        result = run_note_post(article_file, headless=False)
    else:
        print("使用方法: python poster_note.py <記事ファイルパス>")
        print("例: python poster_note.py output/20241201_既読スルー.md")
