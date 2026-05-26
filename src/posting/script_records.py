from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import uuid
from typing import TYPE_CHECKING, Any, Callable, Literal
from collections import defaultdict

if TYPE_CHECKING:
    from posting.collection import RequestModel


ScriptType = Literal["setup", "pre-request", "post-response"]


@dataclass
class ScriptExecutionRecord:
    script_type: ScriptType
    script_path: str
    function_name: str
    stdout: str = ""
    stderr: str = ""
    duration_ms: float = 0.0
    exception: str | None = None
    success: bool = False
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def has_output(self) -> bool:
        return bool(self.stdout or self.stderr or self.exception)

    @property
    def status_text(self) -> str:
        if self.success:
            return "Success"
        if self.exception:
            return "Error"
        return "No script"


@dataclass
class RequestExecutionRecord:
    request_key: str
    execution_id: str
    request_name: str
    timestamp: datetime = field(default_factory=datetime.now)
    setup_record: ScriptExecutionRecord | None = None
    pre_request_record: ScriptExecutionRecord | None = None
    post_response_record: ScriptExecutionRecord | None = None

    @property
    def has_any_output(self) -> bool:
        return any(
            record.has_output
            for record in [
                self.setup_record,
                self.pre_request_record,
                self.post_response_record,
            ]
            if record is not None
        )

    @property
    def total_duration_ms(self) -> float:
        total = 0.0
        for record in [
            self.setup_record,
            self.pre_request_record,
            self.post_response_record,
        ]:
            if record is not None:
                total += record.duration_ms
        return total

    def get_record(self, script_type: ScriptType) -> ScriptExecutionRecord | None:
        if script_type == "setup":
            return self.setup_record
        elif script_type == "pre-request":
            return self.pre_request_record
        elif script_type == "post-response":
            return self.post_response_record
        return None

    def set_record(self, script_type: ScriptType, record: ScriptExecutionRecord) -> None:
        if script_type == "setup":
            self.setup_record = record
        elif script_type == "pre-request":
            self.pre_request_record = record
        elif script_type == "post-response":
            self.post_response_record = record


class RequestKeyManager:
    def __init__(self) -> None:
        self._unsaved_keys: dict[int, str] = {}

    def get_key(self, request: RequestModel) -> str:
        if request.path is not None:
            return str(request.path.resolve())

        req_id = id(request)
        if req_id not in self._unsaved_keys:
            self._unsaved_keys[req_id] = f"unsaved:{uuid.uuid4().hex}"
        return self._unsaved_keys[req_id]

    def has_unsaved_key(self, request: RequestModel) -> bool:
        return id(request) in self._unsaved_keys

    def get_unsaved_key(self, request: RequestModel) -> str | None:
        return self._unsaved_keys.get(id(request))

    def clear_unsaved_key(self, request: RequestModel) -> None:
        req_id = id(request)
        if req_id in self._unsaved_keys:
            del self._unsaved_keys[req_id]

    def has_key(self, request: RequestModel) -> bool:
        if request.path is not None:
            return True
        return id(request) in self._unsaved_keys

    def clear(self) -> None:
        self._unsaved_keys.clear()


class ScriptRecordManager:
    def __init__(self) -> None:
        self._key_manager = RequestKeyManager()
        self._records: dict[str, list[RequestExecutionRecord]] = defaultdict(list)
        self._current_request_key: str | None = None

    @property
    def key_manager(self) -> RequestKeyManager:
        return self._key_manager

    def get_key(self, request: RequestModel) -> str:
        return self._key_manager.get_key(request)

    def set_current_request(self, request_key: str) -> None:
        self._current_request_key = request_key

    def set_current_request_by_model(self, request: RequestModel) -> str:
        key = self.get_key(request)
        self._current_request_key = key
        return key

    def get_current_request_key(self) -> str | None:
        return self._current_request_key

    def migrate_records(self, old_key: str, new_key: str) -> bool:
        if old_key == new_key:
            return False

        old_records = self._records.get(old_key, [])
        if not old_records:
            return False

        new_records = self._records.get(new_key, [])
        new_records.extend(old_records)
        new_records.sort(key=lambda r: r.timestamp, reverse=True)

        self._records[new_key] = new_records
        del self._records[old_key]

        if self._current_request_key == old_key:
            self._current_request_key = new_key

        return True

    def migrate_unsaved_to_saved(
        self, request: RequestModel, new_path: Path
    ) -> tuple[bool, str]:
        unsaved_key = self._key_manager.get_unsaved_key(request)
        new_key = str(new_path.resolve())
        
        if unsaved_key is None:
            if self._current_request_key and self._current_request_key.startswith("unsaved:"):
                pass
            return False, new_key

        migrated = self.migrate_records(unsaved_key, new_key)
        self._key_manager.clear_unsaved_key(request)
        
        if not migrated and self._current_request_key == unsaved_key:
            self._current_request_key = new_key
            
        return migrated, new_key

    def add_request_execution_for_model(
        self, request: RequestModel, execution_id: str | None = None
    ) -> RequestExecutionRecord:
        request_key = self.get_key(request)
        request_name = request.name or "Unnamed Request"
        return self.add_request_execution(request_key, request_name, execution_id)

    def add_request_execution(
        self, request_key: str, request_name: str, execution_id: str | None = None
    ) -> RequestExecutionRecord:
        if execution_id is None:
            execution_id = uuid.uuid4().hex
        record = RequestExecutionRecord(
            request_key=request_key,
            execution_id=execution_id,
            request_name=request_name,
        )
        self._records[request_key].insert(0, record)
        return record

    def get_records(self, request_key: str) -> list[RequestExecutionRecord]:
        return self._records.get(request_key, [])

    def get_records_for_model(self, request: RequestModel) -> list[RequestExecutionRecord]:
        return self.get_records(self.get_key(request))

    def get_latest(self, request_key: str) -> RequestExecutionRecord | None:
        records = self.get_records(request_key)
        return records[0] if records else None

    def get_latest_for_model(self, request: RequestModel) -> RequestExecutionRecord | None:
        return self.get_latest(self.get_key(request))

    def get_by_execution_id(
        self, request_key: str, execution_id: str
    ) -> RequestExecutionRecord | None:
        for record in self.get_records(request_key):
            if record.execution_id == execution_id:
                return record
        return None

    def clear_records(self, request_key: str) -> None:
        if request_key in self._records:
            del self._records[request_key]

    def clear_records_for_model(self, request: RequestModel) -> None:
        self.clear_records(self.get_key(request))

    def clear_all(self) -> None:
        self._records.clear()
        self._key_manager.clear()

    def has_records(self, request_key: str) -> bool:
        return len(self._records.get(request_key, [])) > 0

    def has_records_for_model(self, request: RequestModel) -> bool:
        return self.has_records(self.get_key(request))
