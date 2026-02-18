"""
i-web 採用マイページ 面談予約スロット監視スクリプト

使い方:
  1. 下記「利用者設定」セクションを編集
  2. pip install playwright winotify && playwright install chromium
  3. python check_slots.py
"""

import time
import sys
import winsound
from datetime import datetime

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  利用者設定
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# ── 認証情報 ──
URL_LOGIN = "<ログインURL>"       # 例: "https://mypage.3010.i-webs.jp/abc2027/"
USER_ID = "<ユーザーID>"          # 例: "ABC001234"
PASSWORD = "<パスワード>"         # 例: "p@ssw0rd"

# ── ログインページ判定 ──
# URLの末尾パスでログインページかどうかを判定する。
# URL_LOGIN のパス末尾と合わせること。
LOGIN_PATH_SUFFIX = "<URLパス末尾>"  # 例: "/abc2027"

# ── ページ遷移セレクタ ──
# ダッシュボードから予約一覧ページに辿り着くまでのセレクタ。
# i-web の選考ステップIDは企業・選考段階ごとに異なる。
BOOKING_ENTRY_SELECTOR = "<申込ボタンのセレクタ>"  # 例: "#nyuuryoku07"
BOOKING_START_SELECTOR = "a.btn_w160b"              # 予約開始ボタン（i-web共通）

# ── ログインフォームセレクタ（i-web 共通のため通常変更不要）──
SELECTOR_USER_ID = "#gksid"
SELECTOR_PASSWORD_ID = "!gkspw"   # DOM ID に ! を含むため evaluate で操作
SELECTOR_LOGIN_BTN = "#loginbtn"

# ── 空き枠判定キーワード（i-web 共通のため通常変更不要）──
SOLDOUT_TEXT = "満席"
HEADER_TEXT = "予約状況"

# ── 通知メッセージ ──
NOTIFICATION_TITLE = "<通知タイトル>"  # 例: "予約枠が空きました！"
NOTIFICATION_BODY = "<通知本文>"       # 例: "○○社 最終面接の予約枠に空きが出ました。"

# ── 動作パラメータ ──
REFRESH_INTERVAL = 15        # 秒 — 満席時のリフレッシュ間隔
PAGE_TIMEOUT = 30_000        # ms — ページ読み込みタイムアウト
NAV_TIMEOUT = 15_000         # ms — ナビゲーション要素の待ち時間
MAX_CONSECUTIVE_ERRORS = 10  # 連続エラー上限（超えたら終了）

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  以下、ロジック本体（通常は編集不要）
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


def log(msg: str):
    """タイムスタンプ付きログ"""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def notify_available(details: str = ""):
    """空き枠検知時の通知"""
    log(f"🎉 空き枠を検知しました！ {details}")

    # ビープ音を5回鳴らす（目立つように）
    for _ in range(5):
        winsound.Beep(1000, 500)   # 1000Hz, 500ms
        time.sleep(0.3)

    # Windowsトースト通知
    try:
        from winotify import Notification
        toast = Notification(
            app_id="面談予約チェッカー",
            title=f"🎉 {NOTIFICATION_TITLE}",
            msg=f"{NOTIFICATION_BODY}\n{details}",
            duration="long",
        )
        toast.set_audio(
            sound=winsound,  # use default
            loop=False,
        )
        toast.show()
    except Exception as e:
        log(f"トースト通知エラー（ビープ音は鳴っています）: {e}")


def is_login_page(page) -> bool:
    """現在のページがログインページかどうか判定"""
    return "login" in page.url or page.url.rstrip("/").endswith(LOGIN_PATH_SUFFIX)


def do_login(page):
    """ログイン処理"""
    log("ログインページへ移動...")
    page.goto(URL_LOGIN, timeout=PAGE_TIMEOUT)
    page.wait_for_load_state("domcontentloaded")

    log("ログイン情報を入力中...")
    page.fill(SELECTOR_USER_ID, USER_ID)
    # パスワードフィールドのIDに特殊文字(!)があるため evaluate で設定
    page.evaluate(
        f"""(pw) => {{ document.getElementById('{SELECTOR_PASSWORD_ID}').value = pw; }}""",
        PASSWORD,
    )
    page.click(SELECTOR_LOGIN_BTN)
    page.wait_for_load_state("networkidle", timeout=PAGE_TIMEOUT)
    log(f"ログイン後URL: {page.url}")

    if is_login_page(page):
        raise RuntimeError("ログインに失敗しました（ログインページのまま）")
    log("✅ ログイン成功")


def navigate_to_booking(page):
    """ダッシュボードから予約一覧ページへ遷移"""
    # ステップ1: 申込/確認 ボタン
    log("ダッシュボード → 申込/確認 をクリック...")
    page.wait_for_selector(BOOKING_ENTRY_SELECTOR, timeout=NAV_TIMEOUT)
    page.click(BOOKING_ENTRY_SELECTOR)
    page.wait_for_load_state("networkidle", timeout=PAGE_TIMEOUT)

    # セッション切れチェック
    if is_login_page(page):
        raise SessionExpired()

    # ステップ2: 予約開始 ボタン
    log("ガイダンスページ → 予約開始 をクリック...")
    page.wait_for_selector(BOOKING_START_SELECTOR, timeout=NAV_TIMEOUT)
    page.click(BOOKING_START_SELECTOR)
    page.wait_for_load_state("networkidle", timeout=PAGE_TIMEOUT)

    # セッション切れチェック
    if is_login_page(page):
        raise SessionExpired()

    log(f"予約一覧ページ: {page.url}")


class SessionExpired(Exception):
    """セッション切れを表す例外"""
    pass


def check_availability(page) -> tuple[bool, str]:
    """
    予約一覧ページで空き枠を確認する。
    Returns: (空きあり?, 詳細文字列)
    """
    rows = page.query_selector_all("table tr")

    available_slots = []
    for row in rows:
        text = row.inner_text()
        # ヘッダー行やフッター行をスキップ
        if HEADER_TEXT in text or not text.strip():
            continue
        # 満席でない行 = 空き枠の可能性
        if SOLDOUT_TEXT not in text:
            available_slots.append(text.strip().replace("\t", " | "))

    if available_slots:
        details = "\n".join(available_slots[:5])  # 最大5件表示
        return True, details

    # soldout クラスでないボタンやリンクがあるかもチェック
    non_soldout = page.query_selector_all(
        "table td:not(:has(.soldout)) a, table td:not(:has(.soldout)) button"
    )
    if non_soldout:
        return True, "予約可能なボタンが見つかりました"

    return False, ""


def main():
    log("=" * 50)
    log("面談予約スロット監視を開始します")
    log(f"対象: {URL_LOGIN}")
    log(f"リフレッシュ間隔: {REFRESH_INTERVAL}秒")
    log("=" * 50)

    consecutive_errors = 0

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        needs_login = True
        check_count = 0

        try:
            while True:
                try:
                    # ── ログイン ──
                    if needs_login or is_login_page(page):
                        do_login(page)
                        navigate_to_booking(page)
                        needs_login = False

                    # ── 空き枠チェック ──
                    check_count += 1
                    log(f"[#{check_count}] 予約状況を確認中...")

                    available, details = check_availability(page)

                    if available:
                        notify_available(details)
                        # 通知後もブラウザを閉じずにユーザーが確認できるように待機
                        log("空き枠を検知しました。ブラウザを開いて確認してください。")
                        log("Ctrl+C で終了します。")
                        while True:
                            winsound.Beep(800, 300)
                            time.sleep(10)
                    else:
                        log(f"[#{check_count}] 全枠満席 — {REFRESH_INTERVAL}秒後にリフレッシュ")

                    consecutive_errors = 0  # 成功したのでリセット

                    # ── 待機 & リフレッシュ ──
                    time.sleep(REFRESH_INTERVAL)

                    try:
                        page.reload(timeout=PAGE_TIMEOUT)
                        page.wait_for_load_state("networkidle", timeout=PAGE_TIMEOUT)
                    except PlaywrightTimeout:
                        log("⚠ ページリロードがタイムアウト — 再ログインします")
                        needs_login = True
                        continue

                    # リロード後にログインページに飛ばされた場合
                    if is_login_page(page):
                        log("⚠ セッションが切れました — 再ログインします")
                        needs_login = True

                except SessionExpired:
                    log("⚠ セッション切れを検知 — 再ログインします")
                    needs_login = True
                    consecutive_errors += 1

                except PlaywrightTimeout as e:
                    log(f"⚠ タイムアウト: {e} — 再ログインします")
                    needs_login = True
                    consecutive_errors += 1

                except Exception as e:
                    log(f"❌ エラー: {e}")
                    consecutive_errors += 1

                if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                    log(f"❌ 連続エラーが{MAX_CONSECUTIVE_ERRORS}回に達しました。終了します。")
                    sys.exit(1)

                if consecutive_errors > 0:
                    wait = min(consecutive_errors * 5, 60)
                    log(f"  → {wait}秒待機してリトライ...")
                    time.sleep(wait)

        except KeyboardInterrupt:
            log("\n⏹ ユーザーにより終了されました")
        finally:
            browser.close()
            log("ブラウザを閉じました。終了。")


if __name__ == "__main__":
    main()
