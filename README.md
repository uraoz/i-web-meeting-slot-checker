## i-web 採用マイページ 面談予約スロット監視スクリプト

採用マイページ（i-web）で予約枠が空くのを監視し、
空いたらWindows通知を鳴らす汎用スクリプト。

### 使い方
  1. 下記「利用者設定」セクションを自分の環境に合わせて編集
  2. pip install playwright winotify && playwright install chromium
  3. python check_slots.py
