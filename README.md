# Falcon BMS Browser Telemetry

Falcon BMS の Shared Memory を UDP JSON 化し、ブラウザでリアルタイム確認するためのプロジェクトです。

- できるだけ多くのデータを送るため、主要値に加えて `falcon_raw` / `frame` に詳細を含めます
- Web UI でメトリクス表示、トレンド、キー検索、最新ペイロード確認ができます
- Falcon未起動でも `falcon_bms_mock_sender.py` で画面確認できます

## 構成

- `falcon_bms_udp_bridge.py`
  - Windows上で Falcon BMS の共有メモリ `FalconSharedMemoryArea` を読み取り
  - UDP JSON を送信
- `falcon_bms_telemetry_hub.py`
  - UDP受信
  - キー平坦化・検索用インデックス作成
  - HTTPサーバでダッシュボードを配信
- `web/`
  - ブラウザUI (`index.html`, `app.js`, `styles.css`)
- `falcon_bms_mock_sender.py`
  - モックテレメトリ送信
- `launchers/windows/`
  - Windows用起動ラッパー (`.ps1` / `.cmd`)
- `tools/build_portable_bundle.py`
  - 別環境へ持ち出すための最小構成バンドルを生成

## 1. Hub起動（受信側）

```bash
python3 falcon_bms_telemetry_hub.py --udp-bind 0.0.0.0 --udp-port 16600 --http-bind 0.0.0.0 --http-port 8767
```

ブラウザで以下を開きます。

- `http://127.0.0.1:8767`

オプション:

- `--history-sec 120` : トレンド履歴秒数
- `--max-keys 10000` : 保持キー上限
- `--out telemetry.ndjson` : 受信データをNDJSON保存

## 2. Bridge起動（Falcon BMSを動かしているWindows側）

```bash
python falcon_bms_udp_bridge.py --host 127.0.0.1 --port 16600 --hz 20
```

WSL/Linux側Hubへ送る場合は `--host` をHub側IPにします。

```bash
python falcon_bms_udp_bridge.py --host 172.31.xxx.xxx --port 16600 --hz 20
```

主なオプション:

- `--area-name FalconSharedMemoryArea`
- `--invert-z` (高度符号が逆の環境向け)
- `--no-raw` (`falcon_raw` ブロックを省略して軽量化)
- `--print-json`
- `--adi-pwm-center 512` : ADI localizer / glide slope を変換するPWM中心値
- `--adi-pwm-max 1023` : ADI localizer / glide slope を変換するPWM最大値
- `--adi-pwm-scale 1.0` : `AdiIlsHorPos` / `AdiIlsVerPos` に掛けるスケール
- `--adi-pwm-invert-localizer` : ローカライザPWMの符号反転
- `--adi-pwm-invert-glideslope` : グライドスロープPWMの符号反転

## 3. モック送信でUI確認

Hub起動後に別ターミナルで:

```bash
python3 falcon_bms_mock_sender.py --host 127.0.0.1 --port 16600 --hz 20
```

## 4. Windowsラッパーで起動

`launchers/windows/` 配下に、Windows PowerShell / ダブルクリック向けのラッパーを用意しています。

- `start_hub.cmd`
- `start_bridge.cmd`
- `start_mock.cmd`
- `start_local_demo.cmd`

設定を固定したい場合は、`launchers/windows/config.ps1.example` を `config.ps1` にコピーして値を編集します。

例:

```powershell
Copy-Item .\launchers\windows\config.ps1.example .\launchers\windows\config.ps1
```

その後、以下のどちらでも起動できます。

```powershell
.\launchers\windows\start_hub.ps1
.\launchers\windows\start_bridge.ps1
```

または:

```powershell
.\launchers\windows\start_hub.cmd
.\launchers\windows\start_bridge.cmd
```

`start_local_demo.cmd` は Hub と Mock を別ウィンドウで立ち上げ、手早くブラウザ確認したいとき向けです。

## 5. 別環境向けバンドル生成

不要なログや `__pycache__` を除いて、配布しやすい最小構成を `dist/` に出力できます。

```bash
python3 tools/build_portable_bundle.py
```

生成物:

- `dist/falcon-bms-browser-telemetry-portable/`
- `dist/falcon-bms-browser-telemetry-portable.zip`

別PCでは zip を展開して、`launchers/windows/` 配下の `.cmd` または `.ps1` を使えば起動できます。

## 取得データ（主なカテゴリ）

- 速度: IAS/TAS/Mach
- 姿勢: Pitch/Bank/Yaw, AoA/Beta, G
- 高度: ASL/AGL(取得時)
- エンジン: RPM, Fuel Flow, Nozzle, FTIT, Oil
- 燃料: Internal/External/Total/Fwd/Aft/EPU
- 脚: Left/Nose/Right, 状態
- ナビ: ILS/HSI関連、コース偏差、ビーコン情報
- 派生値: `frame.navigation.adi_pwm.localizer` / `frame.navigation.adi_pwm.glideslope`
- DED/PFL: 行テキスト + 反転ビット
- RWR: object count, contacts, raw arrays
- `falcon_raw`: Shared Memoryの生値をほぼそのまま

### ADI -> PWM 指示値

`frame.navigation.adi_ils_hor_pos` と `frame.navigation.adi_ils_ver_pos` から、
中心 `512` / 最大 `1023` の10bit PWM指示値を生成します。既定では:

- `normalized = clamp(source * scale, -1.0, 1.0)`
- `pwm_raw = round(center + normalized * min(center, max - center))`

生成されるフィールド例:

- `frame.navigation.adi_pwm.localizer.source`
- `frame.navigation.adi_pwm.localizer.normalized`
- `frame.navigation.adi_pwm.localizer.pwm_raw`
- `frame.navigation.adi_pwm.localizer.duty_cycle`
- `frame.navigation.adi_pwm.glideslope.*`

## 別環境へ渡すときの最小手順

1. このPCで `python3 tools/build_portable_bundle.py` を実行
2. `dist/falcon-bms-browser-telemetry-portable.zip` を別PCへコピー
3. 展開先で必要なら `launchers/windows/config.ps1.example` を `config.ps1` にコピーして編集
4. 受信側では `start_hub.cmd`
5. Falcon BMS 側では `start_bridge.cmd`

## トラブルシュート

- 共有メモリが開けない
  - Falcon BMSを起動して3Dコクピットに入る
  - Shared Memory設定を確認する
- `Shared memory is smaller than expected`
  - `Falcon BMS.cfg` の `g_bSharedMemV2` を確認（環境によっては `0` が必要）
- Webで更新されない
  - Bridgeの送信先IP/ポートとHubのUDP待受を再確認

## 参考起動例（同一WindowsPC）

1. `python falcon_bms_udp_bridge.py --host 127.0.0.1 --port 16600 --hz 20`
2. `python falcon_bms_telemetry_hub.py --udp-bind 127.0.0.1 --udp-port 16600 --http-bind 127.0.0.1 --http-port 8767`
3. ブラウザで `http://127.0.0.1:8767`
