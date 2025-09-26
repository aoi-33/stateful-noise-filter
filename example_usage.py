"""
ノイズフィルターライブラリの使用例
"""

from datetime import datetime, timezone
import json
import tempfile
from noise_filter_lib import create_noise_filter, process_detection_data, NoiseFilterConfig, NoiseFilter


def example_basic_usage():
    """基本的な使用例"""
    print("=== 基本的な使用例 ===")
    
    # 1. ノイズフィルターを作成
    noise_filter = create_noise_filter(
        max_one_noise=300.0,  # 5分
        max_zero_noise=4.0,   # 4秒
    )
    
    # 2. 初期データを準備（エンティティIDとusageを一緒に定義）
    initial_data = {
        "box_1": {"usage": "floor"},      # not_exist
        "box_2": {"usage": "box"},        # exist
        "box_3": {"usage": "floor"}       # not_exist
    }
    
    # 3. 初期化
    init_timestamp = datetime.now(tz=timezone.utc).timestamp()
    success = noise_filter.initialize(
        initial_data=initial_data,
        init_timestamp=init_timestamp,
    )
    
    if not success:
        print("初期化に失敗しました")
        return
    
    print("初期化完了")
    print("初期状態:", noise_filter.get_state())
    
    # 4. 検出結果を処理
    detection_results = [
        {"entity_id": "box_1", "usage": "box"},   # 変化: floor -> box
        {"entity_id": "box_2", "usage": "box"},   # 変化なし: box -> box
        {"entity_id": "box_3", "usage": "floor"}  # 変化なし: floor -> floor
    ]
    
    current_timestamp = init_timestamp + 10  # 10秒後
    
    trigger_dict, processed = process_detection_data(
        noise_filter, detection_results, current_timestamp
    )
    
    print(f"トリガー: {trigger_dict}")
    print(f"処理されたエンティティ: {processed}")
    print("状態変化後:", noise_filter.get_state())
    print("タイムスタンプ:", noise_filter.get_timestamps())


def example_noise_filtering():
    """ノイズフィルタリングの例"""
    print("\n=== ノイズフィルタリングの例 ===")
    
    noise_filter = create_noise_filter(max_one_noise=10.0, max_zero_noise=2.0)
    
    # 初期化
    entity_ids = ["sensor_1"]
    initial_data = {"sensor_1": {"usage": "floor"}}  # not_exist
    init_ts = datetime.now(tz=timezone.utc).timestamp()
    
    noise_filter.initialize(
        entity_ids=entity_ids,
        initial_data=initial_data,
        init_timestamp=init_ts,
    )
    print("初期状態:", noise_filter.get_state())
    
    # シミュレーション: 短期間の検出（ノイズとして扱われる）
    print("\n--- 短期間の検出（ノイズ） ---")
    
    # 1秒後: 検出
    ts1 = init_ts + 1
    results1 = [{"entity_id": "sensor_1", "usage": "box"}]
    trigger_dict, _ = process_detection_data(noise_filter, results1, ts1)
    print(f"1秒後 - トリガー: {trigger_dict}, 状態: {noise_filter.get_state()}")
    
    # 2秒後: 非検出（ノイズとして確定）
    ts2 = init_ts + 3
    results2 = [{"entity_id": "sensor_1", "usage": "floor"}]
    trigger_dict, _ = process_detection_data(noise_filter, results2, ts2)
    print(f"3秒後 - トリガー: {trigger_dict}, 状態: {noise_filter.get_state()}")
    
    # 長期間の検出
    print("\n--- 長期間の検出（確定） ---")
    
    # 再度検出開始
    ts3 = init_ts + 10
    results3 = [{"entity_id": "sensor_1", "usage": "box"}]
    trigger_dict, _ = process_detection_data(noise_filter, results3, ts3)
    print(f"10秒後 - トリガー: {trigger_dict}, 状態: {noise_filter.get_state()}")
    
    # 長時間経過後（ノイズ時間を超過）
    ts4 = init_ts + 25  # 15秒間継続
    results4 = [{"entity_id": "sensor_1", "usage": "box"}]
    trigger_dict, _ = process_detection_data(noise_filter, results4, ts4)
    print(f"25秒後 - トリガー: {trigger_dict}, 状態: {noise_filter.get_state()}")


def example_state_persistence():
    """状態の永続化の例"""
    print("\n=== 状態の永続化の例 ===")
    
    # 1. 状態を作成して保存
    noise_filter = create_noise_filter()
    entity_ids = ["device_1", "device_2"]
    initial_data = {
        "device_1": {"usage": "box"},
        "device_2": {"usage": "floor"}
    }
    
    noise_filter.initialize(
        entity_ids=entity_ids,
        initial_data=initial_data,
    )
    
    # いくつかの状態変化
    detection_results = [
        {"entity_id": "device_1", "usage": "floor"},
        {"entity_id": "device_2", "usage": "box"}
    ]
    process_detection_data(noise_filter, detection_results)
    
    print("保存前の状態:", noise_filter.get_state())
    
    # 状態を保存
    with tempfile.NamedTemporaryFile(delete=False, suffix=".json") as fp:
        save_path = fp.name

    noise_filter.save_state(save_path)
    print(f"状態を {save_path} に保存しました")
    
    # 2. 新しいインスタンスで状態を復元
    noise_filter2 = create_noise_filter()
    restore_data = noise_filter2.load_state(save_path)
    
    if restore_data:
        noise_filter2.initialize(
            entity_ids=entity_ids,
            initial_data=initial_data,  # 使用されない（復元データが優先）
            restore_data=restore_data,
        )
        print("復元後の状態:", noise_filter2.get_state())
        print("復元後のタイムスタンプ:", noise_filter2.get_timestamps())
    else:
        print("状態の復元に失敗しました")


def example_custom_config():
    """カスタム設定の例"""
    print("\n=== カスタム設定の例 ===")
    
    # カスタム設定を作成
    custom_config = NoiseFilterConfig(
        max_one_noise_duration=60.0,  # 1分
        max_zero_noise_duration=10.0,  # 10秒
        # カスタム状態（必要に応じて）
        states=['active', 'inactive', 'pending', 'error'],
        # カスタム遷移（簡略化した例）
        transitions=[
            {'trigger': 'activate', 'source': 'inactive', 'dest': 'active'},
            {'trigger': 'deactivate', 'source': 'active', 'dest': 'inactive'},
            {'trigger': 'pending', 'source': '*', 'dest': 'pending'},
        ]
    )
    
    noise_filter = NoiseFilter(custom_config)

    noise_filter.initialize(
        entity_ids=["device"],
        initial_data={"device": {"state": "inactive"}},
    )

    print("カスタム設定が適用されました")
    print(f"現在の状態: {noise_filter.get_state()}")
    noise_filter.transition({"device": "activate"})
    print(f"状態遷移後: {noise_filter.get_state()}")


def example_restore_without_filesystem():
    """復元データを直接渡す例"""
    print("\n=== 直接復元データを渡す例 ===")

    snapshot = {
        "config": {
            "max_one_noise_duration": 120.0,
            "max_zero_noise_duration": 5.0,
        },
        "data": {
            "sensor_a": {
                "state": "exist",
                "confirmed_ts": datetime.now(tz=timezone.utc).timestamp(),
                "probable_ts": None,
            }
        },
    }

    noise_filter = create_noise_filter()
    noise_filter.initialize(
        entity_ids=["sensor_a"],
        initial_data={"sensor_a": {"usage": "floor"}},
        restore_data=snapshot,
    )

    print(f"復元後の状態: {noise_filter.get_state()}")
    print(f"復元後の設定: one={noise_filter.config.max_one_noise_duration}, zero={noise_filter.config.max_zero_noise_duration}")


if __name__ == "__main__":
    try:
        example_basic_usage()
        example_noise_filtering()
        example_state_persistence()
        example_custom_config()
        example_restore_without_filesystem()
        print("\n全ての例が正常に実行されました")
    except Exception as e:
        print(f"エラーが発生しました: {e}")
        import traceback
        traceback.print_exc()
