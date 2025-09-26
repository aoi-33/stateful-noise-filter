"""
Noise Filter Library for State Machine-based Data Processing

このライブラリは状態機械を使用したノイズフィルタリング機能を提供します。
主要機能：
- 初期化: 状態機械の初期化とデータ復元
- 遷移: 状態遷移の実行
- ノイズ除去: 時間ベースのノイズフィルタリング
"""

from datetime import datetime, timezone
import json
import os
from typing import Dict, List, Optional, Any, Tuple

try:
    from transitions import Machine  # type: ignore
except ImportError:  # pragma: no cover - fallback for environments without transitions
    class Machine:  # minimal fallback state machine
        """Simple state machine fallback when transitions library is unavailable."""

        def __init__(
            self,
            model: Any,
            states: List[str],
            transitions: List[Dict[str, Any]],
            initial: str,
        ) -> None:
            if initial not in states:
                raise ValueError(f"Initial state '{initial}' is not in provided states.")

            self._model = model
            self._states = set(states)
            self._handlers: Dict[str, List[Dict[str, Any]]] = {}

            for transition in transitions:
                trigger = transition["trigger"]
                self._handlers.setdefault(trigger, []).append(transition)

            model.state = initial

            for trigger_name in self._handlers:
                setattr(model, trigger_name, self._build_trigger(trigger_name))

        def _build_trigger(self, trigger_name: str):
            def _trigger():
                current_state = getattr(self._model, "state", None)
                candidates = self._handlers.get(trigger_name, [])

                for definition in candidates:
                    sources = definition.get("source")
                    if isinstance(sources, (list, tuple, set)):
                        match = current_state in sources
                    else:
                        match = current_state == sources

                    if not match:
                        continue

                    dest = definition.get("dest", current_state)
                    if dest not in self._states:
                        raise ValueError(f"Destination state '{dest}' is not defined.")

                    setattr(self._model, "state", dest)
                    after = definition.get("after")
                    if after:
                        callback = getattr(self._model, after, None)
                        if callable(callback):
                            callback()
                    return

                raise ValueError(
                    f"No transition matches trigger '{trigger_name}' from '{current_state}'."
                )

            return _trigger


class NoiseFilterConfig:
    """ノイズフィルタリングの設定クラス"""

    _DEFAULT_STATES = [
        'exist',
        'exist_probably',
        'not_exist',
        'not_exist_probably',
        'error',
    ]

    _DEFAULT_TRANSITIONS = [
        # exist ->
        {'trigger': 'detect', 'source': 'exist', 'dest': 'exist'},
        {'trigger': 'not_detect', 'source': 'exist', 'dest': 'not_exist_probably', 'after': 'on_enter_probably_state'},
        {'trigger': 'confirm', 'source': 'exist', 'dest': 'error'},
        # not_exist_probably ->
        {'trigger': 'detect', 'source': 'not_exist_probably', 'dest': 'exist', 'after': 'on_return_confirmed_state'},
        {'trigger': 'not_detect', 'source': 'not_exist_probably', 'dest': 'not_exist_probably'},
        {'trigger': 'confirm', 'source': 'not_exist_probably', 'dest': 'not_exist', 'after': 'on_enter_confirmed_state'},
        # not_exist ->
        {'trigger': 'detect', 'source': 'not_exist', 'dest': 'exist_probably', 'after': 'on_enter_probably_state'},
        {'trigger': 'not_detect', 'source': 'not_exist', 'dest': 'not_exist'},
        {'trigger': 'confirm', 'source': 'not_exist', 'dest': 'error'},
        # exist_probably ->
        {'trigger': 'detect', 'source': 'exist_probably', 'dest': 'exist_probably'},
        {'trigger': 'not_detect', 'source': 'exist_probably', 'dest': 'not_exist', 'after': 'on_return_confirmed_state'},
        {'trigger': 'confirm', 'source': 'exist_probably', 'dest': 'exist', 'after': 'on_enter_confirmed_state'},
    ]

    def __init__(
        self,
        max_one_noise_duration: float = 300.0,
        max_zero_noise_duration: float = 4.0,
        states: Optional[List[str]] = None,
        transitions: Optional[List[Dict[str, Any]]] = None,
    ):
        """
        Args:
            max_one_noise_duration: '1'ノイズの最大許容時間（秒）
            max_zero_noise_duration: '0'ノイズの最大許容時間（秒）
            states: 状態リストを上書きする場合に指定
            transitions: 遷移定義を上書きする場合に指定
        """

        self.max_one_noise_duration = max_one_noise_duration
        self.max_zero_noise_duration = max_zero_noise_duration
        self.states = states or self._DEFAULT_STATES.copy()
        self.transitions = transitions or self._DEFAULT_TRANSITIONS.copy()


class StateMachineModel:
    """個別の状態機械モデル"""
    
    def __init__(self, entity_id: str):
        """
        Args:
            entity_id: エンティティID（box_no等）
        """
        self.entity_id = entity_id
        self.state = None
        self.confirmed_ts = None
        self.probable_ts = None
    
    def on_enter_confirmed_state(self, timestamp=None):
        """確定状態に入る時の処理"""
        if timestamp is not None:
            self.confirmed_ts = timestamp
        elif hasattr(self, '_transition_timestamp'):
            self.confirmed_ts = self._transition_timestamp
            delattr(self, '_transition_timestamp')
        else:
            self.confirmed_ts = self.probable_ts
        self.probable_ts = None
        
    def on_return_confirmed_state(self, timestamp=None):
        """確定状態に戻る時の処理"""
        if hasattr(self, '_transition_timestamp'):
            delattr(self, '_transition_timestamp')
        self.probable_ts = None
    
    def on_enter_probably_state(self, timestamp=None):
        """確率状態に入る時の処理"""
        if timestamp is not None:
            ts = timestamp
        elif hasattr(self, '_transition_timestamp'):
            ts = self._transition_timestamp
            delattr(self, '_transition_timestamp')
        else:
            ts = datetime.now(tz=timezone.utc).timestamp()
        
        self.probable_ts = ts


class NoiseFilter:
    """ノイズフィルタリング処理のメインクラス（状態機械クラスタ）"""
    
    def __init__(self, config: NoiseFilterConfig = None):
        """
        Args:
            config: ノイズフィルタの設定
        """
        self.config = config or NoiseFilterConfig()
        self.state_machines = {}
        self.models = {}
        self.initial_state_dict = {}
        
    def is_available(self, entity_id: str = None) -> bool:
        """状態機械が利用可能かどうかを確認
        
        Args:
            entity_id: エンティティID（指定されない場合は全体をチェック）
        
        Returns:
            利用可能かどうか
        """
        if entity_id is not None:
            return entity_id in self.state_machines
        else:
            return len(self.state_machines) > 0
    
    def initialize(
        self,
        entity_ids: Optional[List[str]] = None,
        initial_data: Optional[Dict[str, Dict]] = None,
        init_timestamp: Optional[float] = None,
        restore_data: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """状態機械を初期化

        Args:
            entity_ids: 管理するエンティティIDのリスト
            initial_data: 初期データ {entity_id: {"usage": "floor"}}
            init_timestamp: 初期化時のタイムスタンプ（省略時は現在時刻）
            restore_data: 保存データから復元する場合のデータ

        Returns:
            初期化が成功したかどうか
        """
        if initial_data is not None and not isinstance(initial_data, dict):
            print("Error: initial_data must be a dictionary keyed by entity_id.")
            return False

        if entity_ids is None:
            if initial_data:
                entity_ids = list(initial_data.keys())
            elif restore_data and isinstance(restore_data.get("data"), dict):
                entity_ids = list(restore_data["data"].keys())

        if not entity_ids:
            print("Error: entity_ids are required to initialize state machines.")
            return False

        if init_timestamp is None:
            init_timestamp = datetime.now(tz=timezone.utc).timestamp()

        initial_data = initial_data or {}

        self.state_machines.clear()
        self.models.clear()
        self.initial_state_dict.clear()

        try:
            restore_entries = {}
            if restore_data and isinstance(restore_data.get("data"), dict):
                restore_entries = restore_data["data"]

            restore_config = restore_data.get("config") if isinstance(restore_data, dict) else None
            if isinstance(restore_config, dict):
                self.config.max_one_noise_duration = restore_config.get(
                    "max_one_noise_duration",
                    self.config.max_one_noise_duration,
                )
                self.config.max_zero_noise_duration = restore_config.get(
                    "max_zero_noise_duration",
                    self.config.max_zero_noise_duration,
                )

            for entity_id in entity_ids:
                data = initial_data.get(entity_id) if initial_data else {}
                if data is not None and not isinstance(data, dict):
                    print(f"Error: Invalid data format for entity {entity_id}. Expected dict.")
                    return False

                model = StateMachineModel(entity_id)

                restored = restore_entries.get(entity_id, {}) if restore_entries else {}
                initial_state = restored.get("state")
                confirmed_ts = restored.get("confirmed_ts")
                probable_ts = restored.get("probable_ts")

                if initial_state is None:
                    initial_state = self._convert_usage_to_state(data or {})

                if initial_state is None or initial_state not in self.config.states:
                    print(f"Error: Invalid initial state '{initial_state}' for entity {entity_id}")
                    return False

                if confirmed_ts is None:
                    confirmed_ts = init_timestamp

                model.probable_ts = probable_ts
                model.confirmed_ts = confirmed_ts

                self.models[entity_id] = model
                self.initial_state_dict[entity_id] = initial_state

                self.state_machines[entity_id] = Machine(
                    model=model,
                    states=self.config.states,
                    transitions=self.config.transitions,
                    initial=initial_state,
                )

                if model.state != initial_state:
                    print(f"Error: State initialization failed for entity {entity_id}")
                    return False

            return True

        except Exception as e:
            print(f"Error during initialization: {e}")
            return False
    
    def _convert_usage_to_state(self, data: Dict) -> str:
        """使用状況データを状態に変換"""
        if not isinstance(data, dict):
            print(f"Error: data must be a dictionary, got {type(data)}")
            return None
        
        if "state" in data:
            state = data["state"]
            if state in self.config.states:
                return state
            print(f"Warning: Provided state '{state}' is invalid. Falling back to usage-based mapping.")

        usage = data.get("usage")
        if usage is None:
            print("Error: 'usage' key is required in data")
            return None
        
        # 使用状況に基づいて状態を決定
        if usage == "floor":
            return "not_exist"
        elif usage in ["box", "object", "item"]:  # より柔軟な判定
            return "exist"
        else:
            print(f"Warning: Unknown usage '{usage}', defaulting to 'error' state")
            return "error"
    
    def process_noise(self, 
                     detection_results: List[Dict],
                     current_timestamp: float = None) -> Dict[str, str]:
        """ノイズ処理を実行してトリガー辞書を生成
        
        Args:
            detection_results: 検出結果のリスト
                               [{"entity_id": "box1", "usage": "floor"}, ...]
            current_timestamp: 現在のタイムスタンプ
        
        Returns:
            トリガー辞書 {entity_id: trigger_name}
        """
        if current_timestamp is None:
            current_timestamp = datetime.now(tz=timezone.utc).timestamp()

        trigger_dict = {}

        if not detection_results:
            return trigger_dict

        for result in detection_results:
            entity_id = result.get("entity_id")
            usage = result.get("usage")

            if entity_id is None or usage is None:
                continue
            
            if entity_id not in self.models:
                continue
            
            model = self.models[entity_id]
            state = model.state
            probable_ts = model.probable_ts
            
            # ノイズ処理ロジック
            if state == 'exist_probably' and usage != "floor":
                if probable_ts is not None and current_timestamp - probable_ts > self.config.max_one_noise_duration:
                    trigger_dict[entity_id] = "confirm"
                else:
                    trigger_dict[entity_id] = "detect"
                    
            elif state == 'not_exist_probably' and usage == "floor":
                if probable_ts is not None and current_timestamp - probable_ts > self.config.max_zero_noise_duration:
                    trigger_dict[entity_id] = "confirm"
                else:
                    trigger_dict[entity_id] = "not_detect"
                    
            else:
                if usage == "floor":
                    trigger_dict[entity_id] = "not_detect"
                else:
                    trigger_dict[entity_id] = "detect"
        
        return trigger_dict
    
    def transition(self, 
                  trigger_dict: Dict[str, str],
                  current_timestamp: float = None) -> List[str]:
        """状態遷移を実行
        
        Args:
            trigger_dict: トリガー辞書 {entity_id: trigger_name}
            current_timestamp: 現在のタイムスタンプ
        
        Returns:
            処理されたエンティティIDのリスト
        """
        processed_entities = []
        
        for entity_id, trigger in trigger_dict.items():
            if entity_id in self.state_machines:
                try:
                    # タイムスタンプを設定
                    if current_timestamp is not None:
                        self.models[entity_id]._transition_timestamp = current_timestamp
                    
                    # 状態遷移を実行
                    getattr(self.models[entity_id], trigger)()
                    processed_entities.append(entity_id)
                    
                except Exception as e:
                    print(f"Error in transition for {entity_id}: {e}")
            else:
                print(f"Entity {entity_id} not found in state machines.")
        
        return processed_entities
    
    def get_state(self, entity_id: str = None) -> Dict:
        """状態を取得
        
        Args:
            entity_id: エンティティID（指定されない場合は全エンティティ）
        
        Returns:
            状態データ
        """
        if entity_id is not None:
            if entity_id in self.models:
                return {entity_id: self.models[entity_id].state}
            else:
                return {}
        else:
            return {eid: model.state for eid, model in self.models.items()}
    
    def get_timestamps(self, entity_id: str = None) -> Dict:
        """タイムスタンプを取得
        
        Args:
            entity_id: エンティティID（指定されない場合は全エンティティ）
        
        Returns:
            タイムスタンプデータ
        """
        if entity_id is not None:
            if entity_id in self.models:
                model = self.models[entity_id]
                return {
                    entity_id: {
                        "confirmed_ts": model.confirmed_ts,
                        "probable_ts": model.probable_ts
                    }
                }
            else:
                return {}
        else:
            return {
                eid: {
                    "confirmed_ts": model.confirmed_ts,
                    "probable_ts": model.probable_ts
                } for eid, model in self.models.items()
            }

    def save_state(self, filepath: str) -> bool:
        """状態をファイルに保存"""
        state_payload = {
            "config": {
                "max_one_noise_duration": self.config.max_one_noise_duration,
                "max_zero_noise_duration": self.config.max_zero_noise_duration,
            },
            "data": {
                entity_id: {
                    "state": model.state,
                    "confirmed_ts": model.confirmed_ts,
                    "probable_ts": model.probable_ts,
                }
                for entity_id, model in self.models.items()
            }
        }

        try:
            with open(filepath, "w", encoding="utf-8") as fp:
                json.dump(state_payload, fp, ensure_ascii=True, indent=2)
        except Exception as exc:
            print(f"Error saving state to {filepath}: {exc}")
            return False

        return True

    def load_state(self, filepath: str) -> Optional[Dict[str, Any]]:
        """状態ファイルを読み込み"""
        if not os.path.exists(filepath):
            print(f"Error: state file {filepath} does not exist.")
            return None

        try:
            with open(filepath, "r", encoding="utf-8") as fp:
                data = json.load(fp)
        except Exception as exc:
            print(f"Error loading state from {filepath}: {exc}")
            return None

        if not isinstance(data, dict) or "data" not in data:
            print(f"Error: Invalid state data in {filepath}.")
            return None

        return data


# 使いやすさのための関数群
def create_noise_filter(max_one_noise: float = 300.0, 
                       max_zero_noise: float = 4.0) -> NoiseFilter:
    """ノイズフィルターを作成
    
    Args:
        max_one_noise: '1'ノイズの最大許容時間（秒）
        max_zero_noise: '0'ノイズの最大許容時間（秒）
    
    Returns:
        NoiseFilterインスタンス
    """
    config = NoiseFilterConfig(
        max_one_noise_duration=max_one_noise,
        max_zero_noise_duration=max_zero_noise
    )
    return NoiseFilter(config)


def process_detection_data(noise_filter: NoiseFilter,
                          detection_results: List[Dict],
                          current_timestamp: float = None) -> Tuple[Dict, List[str]]:
    """検出データを処理
    
    Args:
        noise_filter: NoiseFilterインスタンス
        detection_results: 検出結果
        current_timestamp: 現在のタイムスタンプ
    
    Returns:
        (トリガー辞書, 処理されたエンティティIDリスト)
    """
    trigger_dict = noise_filter.process_noise(detection_results, current_timestamp)
    processed_entities = noise_filter.transition(trigger_dict, current_timestamp)
    return trigger_dict, processed_entities
