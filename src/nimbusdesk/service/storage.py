import copy
import json
import os
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any


class IdempotencyConflictError(ValueError):
    """The same idempotency key was used with different ticket data."""


class StateStorage:
    def __init__(self, path: Path):
        self.path = path
        self.state: dict[str, Any] = {}
        self._lock = threading.RLock()

    def load(self) -> None:
        with self._lock:
            with self.path.open("r", encoding="utf-8") as file:
                state = json.load(file)

            required = {
                "identities",
                "accounts",
                "service_statuses",
                "tickets",
            }
            if not isinstance(state, dict) or not required.issubset(state):
                raise ValueError("Invalid service state file")

            self.state = state

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path: Path | None = None

        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, prefix=f".{self.path.name}.", suffix=".tmp", delete=False) as file:
                temp_path = Path(file.name)
                json.dump(self.state, file, ensure_ascii=False, indent=2)
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())

            os.chmod(temp_path, 0o666)

            if self.path.exists():
                last_good = self.path.with_suffix(self.path.suffix + ".last_good")
                try:
                    with self.path.open("r", encoding="utf-8") as src:
                        json.load(src)
                    last_good.write_bytes(self.path.read_bytes())
                    os.chmod(last_good, 0o666 & ~self._get_umask())
                except Exception:
                    pass

            os.replace(temp_path, self.path)
        except Exception:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise
    
    @staticmethod
    def _get_umask() -> int:
        import os as _os
        current = _os.umask(0)
        _os.umask(current)
        return current

    def identity(self, user_id: str):
        with self._lock:
            result = next((x for x in self.state["identities"] if x["user_id"] == user_id), None)
            return copy.deepcopy(result)

    def account(self, tenant_id: str):
        with self._lock:
            result = next((x for x in self.state["accounts"] if x["tenant_id"] == tenant_id), None)
            return copy.deepcopy(result)

    def service_status(self, service_id: str, region: str):
        with self._lock:
            result = next((x for x in self.state["service_statuses"] if x["service_id"] == service_id and x["region"] == region), None)
            return copy.deepcopy(result)

    def ticket(self, ticket_id: str, tenant_id: str):
        with self._lock:
            result = next((x for x in self.state["tickets"] if x["ticket_id"] == ticket_id and x["tenant_id"] == tenant_id), None)
            return copy.deepcopy(result)

    def create_ticket(self, *, user_id: str, tenant_id: str, service_id: str, subject: str, description: str, priority: str, idempotency_key: str) -> tuple[dict[str, Any], bool]:
        
        with self._lock:
            identity = self.identity(user_id)
            if identity is None or identity["tenant_id"] != tenant_id:
                raise ValueError("Identity does not belong to tenant")

            if self.account(tenant_id) is None:
                raise ValueError("Unknown tenant")

            if not any(x["service_id"] == service_id for x in self.state["service_statuses"]):
                raise ValueError("Unknown service")

            payload = {
                "user_id": user_id,
                "tenant_id": tenant_id,
                "service_id": service_id,
                "subject": subject,
                "description": description,
                "priority": priority,
            }

            existing = next((x for x in self.state["tickets"] if x.get("tenant_id") == tenant_id and x.get("idempotency_key") == idempotency_key), None)

            if existing is not None:
                existing_payload = {key: existing.get(key) for key in payload}
                if existing_payload != payload:
                    raise IdempotencyConflictError("Idempotency key was already used with different data")
                return copy.deepcopy(existing), False

            ticket = {
                "ticket_id": f"T{uuid.uuid4().hex[:8].upper()}",
                **payload,
                "priority": priority,
                "status": "open",
                "idempotency_key": idempotency_key,
            }

            self.state["tickets"].append(ticket)

            try:
                self._save()
            except Exception:
                self.state["tickets"].remove(ticket)
                raise

            return copy.deepcopy(ticket), True