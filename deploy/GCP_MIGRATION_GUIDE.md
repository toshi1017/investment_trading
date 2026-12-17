# Google Cloud (GCP) 無料枠 移行手順書

本手順書は、**Google Cloud の Always Free（ずっと無料枠：Compute Engine `e2-micro`）** 上に本アプリを移行し、24時間365日自動監視＆LINE通知を稼働させるための完全ガイドです。

---

## STEP 1：Google Cloud アカウント作成＆予算アラート設定（約5分）

1. [Google Cloud コンソール](https://console.cloud.google.com/) に普段お使いの Google アカウントでログインします。
2. 利用規約に同意し、**「無料トライアルを有効化」** から住所・クレジットカードを登録します。
   - ※初回90日間は \$300 の無料クレジットが付与されますが、下記の設定を守れば **トライアル終了後もずっと無料（Always Free）** で稼働します。
3. **【重要】予算アラートを設定する（意図しない課金防止）**
   - 左メニュー **「お支払い」→「予算とアラート」→「予算を作成」**
   - 予算額：**500円**（例）
   - アラートのしきい値：50%（250円）・90%（450円）・100%（500円）でメール通知ON
   - これで万が一設定ミスがあっても即メールで気づけます。

---

## STEP 2：無料枠 VM（`e2-micro`）の作成（約5分）

1. 左メニュー **「Compute Engine」→「VM インスタンス」** を開きます（初回はAPIの有効化に1分ほどかかります）。
2. 上部の **「インスタンスを作成」** をクリックし、以下の通り設定します（**太字項目は無料枠の必須条件**）：

| 項目 | 設定値 | 注意点 |
| :--- | :--- | :--- |
| 名前 | `smart-shield-vm` | 任意 |
| **リージョン** | **`us-west1`（オレゴン）** | **必須**：東京は有料。`us-west1` / `us-central1` / `us-east1` のみ無料枠対象 |
| ゾーン | `us-west1-b` 等（任意） | どれでもOK |
| **マシン構成** | **シリーズ：`E2` ／ マシンタイプ：`e2-micro`** | **必須**：2 vCPU（共有）・メモリ 1GB |
| **OS とストレージ** | 「変更」をクリック →<br>OS：**Ubuntu 24.04 LTS**（x86/64）<br>ブートディスクの種類：**標準永続ディスク**<br>サイズ：**`20` GB** | **必須**：デフォルトの「バランス永続ディスク」は有料なので必ず **標準永続ディスク（30GB以下）** に変更 |
| ファイアウォール | HTTP / HTTPS ともに **チェックを外したまま** | LINE通知専用なら外部ポートを全て閉じておくのが最も安全 |
| ネットワーキング | ネットワークサービス階層：**プレミアム**（デフォルト） | 無料枠（月1GB外向き通信）の対象 |

3. 画面右の「月額見積もり」を確認し、**「作成」** をクリックします（無料枠の適用額は請求時に自動相殺されます）。

---

## STEP 3：コードを Git で取得＆一発セットアップ（約5分）

1. VM一覧で `smart-shield-vm` に緑のチェックがついたら、右側の **「SSH」** ボタンをクリックします（ブラウザ上で黒いターミナル画面が開きます）。
2. 以下のコマンドでリポジトリをクローンします（プライベートリポジトリの場合は GitHub の Personal Access Token をパスワードとして入力するか、SSHキーを登録します）：

```bash
git clone <あなたのGitリポジトリURL>
cd investment_trading
```

3. 付属の自動セットアップスクリプトを実行します（タイムゾーンJST化・スワップ2GB作成・Python環境構築・`systemd`自動起動登録まで一括で完了します）：

```bash
chmod +x deploy/gcp_setup.sh
./deploy/gcp_setup.sh
```

4. `.env` ファイルを開いて、現在のPCで使っている LINE トークン等を貼り付けます：

```bash
nano .env
```

最低限以下を設定します（`APP_HOST="127.0.0.1"` のままで安全です）：

```env
LINE_BOT_TOKEN="あなたのLINEチャネルアクセストークン"
LINE_BOT_USER_ID="あなたのLINEユーザーID"
APP_HOST="127.0.0.1"
APP_PORT="5055"
APP_DEBUG="false"
```

保存：`Ctrl + O` → `Enter` → 終了：`Ctrl + X`

---

## STEP 4：動作確認＆自宅PCのアプリ停止

1. まず GCP 上から **Yahoo Finance のデータ取得が正常に動くか** テストします：

```bash
.venv/bin/python -c "import trading_engine as te; df = te.get_signal_data('EUR/AUD'); print('OK:', len(df), df.index[-1])"
```

`OK: 250 ...` のように表示されれば成功です！

2. サービスを起動します：

```bash
sudo systemctl start smart-shield
sudo systemctl status smart-shield
```

3. ログを確認します：

```bash
tail -f logs/app.log
```

`Background market scanner started (bar-close aligned, active fallback every 5 min).` と表示され、エラーが出ていなければ稼働成功です！

4. **【重要】自宅PC側のアプリを停止する**
   - GCP側が正常稼働したのを確認したら、二重通知を防ぐため自宅PC側の `app.py` を終了してください。

---

## 運用時の便利コマンド（SSH画面で実行）

* **コードを更新して反映する（GitHubへpushした後）**
  ```bash
  cd ~/investment_trading
  git pull
  sudo systemctl restart smart-shield
  ```
* **稼働状況・最新ログの確認**
  ```bash
  sudo systemctl status smart-shield
  tail -n 50 ~/investment_trading/logs/app.log
  ```
* **GCPのダッシュボードを自宅PCのブラウザから一時的に見たい場合（ポートを開けずに安全に閲覧）**
  - GCPのポートは閉じたまま、SSHポートフォワーディング（例：`gcloud compute ssh smart-shield-vm --zone=us-west1-b -- -L 5055:127.0.0.1:5055`）で自宅PCの `http://localhost:5055` から安全に閲覧できます。
