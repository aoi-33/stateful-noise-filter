# Noise Remover Library

状態機械を用いたリアルタイムノイズフィルタリングを提供する Python ライブラリです。監視カメラやセンサーなどから得られる時系列の検出結果を安定化させ、短時間の揺らぎをノイズとして吸収します。

## 主な特徴
- **状態機械ベースの判定**: `exist` / `not_exist` と確率状態を組み合わせ、遷移条件を明示的に管理します。
- **時間閾値によるノイズ抑制**: 「存在」「非存在」を一定時間継続した場合のみ確定し、瞬間的な変化はノイズとして扱います。
- **状態の永続化**: JSON 形式で現在の状態を保存・復元でき、再起動時もシームレスに処理を継続できます。
- **柔軟なカスタマイズ**: 状態・遷移テーブルを差し替えて、用途に合わせたステートマシンに変更可能です。
- **依存関係に柔軟**: `transitions` ライブラリが利用可能ならそちらを優先し、未インストールの場合は同梱の簡易ステートマシンで自動的にフォールバックします。

## セットアップ
Python 3.8 以上を想定しています。高機能な状態管理を行いたい場合は `transitions` をインストールしてください。

```bash
pip install transitions
```

ライブラリ自体はローカルにクローン/配置するだけで利用できます。

## クイックスタート
```python
from datetime import datetime, timezone
from noise_filter_lib import create_noise_filter, process_detection_data

# 1. フィルタ作成（閾値を必要に応じて調整）
noise_filter = create_noise_filter(max_one_noise=300.0, max_zero_noise=4.0)

# 2. 初期化（usage="floor" -> not_exist, usage="box" -> exist）
initial_data = {
    "box_1": {"usage": "floor"},
    "box_2": {"usage": "box"},
}
init_ts = datetime.now(tz=timezone.utc).timestamp()
noise_filter.initialize(initial_data=initial_data, init_timestamp=init_ts)

# 3. 検出結果を処理
results = [
    {"entity_id": "box_1", "usage": "box"},
    {"entity_id": "box_2", "usage": "box"},
]
trigger_dict, processed = process_detection_data(noise_filter, results, init_ts + 10)

print(trigger_dict)          # => {'box_1': 'detect', 'box_2': 'detect'}
print(processed)             # => ['box_1', 'box_2']
print(noise_filter.get_state())
```

より詳細なシナリオ別のサンプルは `example_usage.py` を実行すると確認できます。

```bash
python example_usage.py
```

## ノイズ除去の仕組み
本ライブラリは下記 5 状態を持つステートマシンを各エンティティごとに維持します。

| 状態 | 説明 |
| ---- | ---- |
| `exist` | 対象が存在すると確定している状態 |
| `exist_probably` | 存在が継続するか観測中の状態。`max_one_noise_duration` を超えると `exist` に昇格 |
| `not_exist` | 対象が存在しないと確定している状態 |
| `not_exist_probably` | 非存在が継続するか観測中の状態。`max_zero_noise_duration` を超えると `not_exist` に降格 |
| `error` | 想定外の遷移が起きた場合のフェイルセーフ状態 |

### 遷移の概要
1. `exist` 状態で検出されなくなると `not_exist_probably` へ移行し、一定時間継続したときのみ `not_exist` に確定。
2. `not_exist` 状態で検出されると `exist_probably` へ移行し、同様に継続時間で `exist` に確定。
3. 確率状態 (`*_probably`) の間に元の状態と逆のイベントが届いた場合は、ノイズと判断して元の確定状態へ戻ります。

この仕組みにより、瞬間的な誤検出やセンサーのチャタリングを自然に吸収しつつ、実際の状態変化には敏感に追従します。

## 状態の保存と復元
```python
from noise_filter_lib import create_noise_filter
import tempfile

noise_filter = create_noise_filter()
noise_filter.initialize(initial_data={"device": {"usage": "box"}})

with tempfile.NamedTemporaryFile(delete=False, suffix=".json") as fp:
    path = fp.name

noise_filter.save_state(path)
restore_data = noise_filter.load_state(path)

if restore_data:
    restored = create_noise_filter()
    restored.initialize(entity_ids=["device"], initial_data={}, restore_data=restore_data)
```
保存ファイルには現在の状態・タイムスタンプに加え、ノイズ許容時間の設定値も含まれるため、復元後も同じ条件で処理を再開できます。

## カスタムステートマシン
高度なシナリオでは、自前の状態一覧や遷移テーブルを用意できます。
```python
from noise_filter_lib import NoiseFilterConfig, NoiseFilter

config = NoiseFilterConfig(
    max_one_noise_duration=60.0,
    max_zero_noise_duration=10.0,
    states=['active', 'inactive', 'pending', 'error'],
    transitions=[
        {'trigger': 'activate', 'source': 'inactive', 'dest': 'active'},
        {'trigger': 'deactivate', 'source': 'active', 'dest': 'inactive'},
        {'trigger': 'pending', 'source': '*', 'dest': 'pending'},
    ],
)

noise_filter = NoiseFilter(config)
noise_filter.initialize(entity_ids=["device"], initial_data={"device": {"state": "inactive"}})
noise_filter.transition({"device": "activate"})
```

状態名・トリガー名は任意に変更可能です。既存のノイズ処理ロジックを活用しつつ、用途に合わせた拡張が行えます。

## テスト
単体テストは `unittest` を利用しています。

```bash
python -m unittest
```

## ライセンス
MIT License

## コントリビュート
バグ報告・改善提案は Issue や Pull Request で歓迎します。
