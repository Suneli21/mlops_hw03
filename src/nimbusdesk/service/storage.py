import json
from pathlib import Path
from typing import Any


class StateStorage:
    def __init__(self, path: Path):
        self.path = path
        self.state: dict[str, Any] = {}

    def load(self) -> None:
        with self.path.open("r", encoding="utf-8") as file:
            self.state = json.load(file)

    def identity(self, user_id: str):
        return next((x for x in self.state["identities"] if x["user_id"] == user_id), None)

    def account(self, tenant_id: str):
        return next((x for x in self.state["accounts"] if x["tenant_id"] == tenant_id), None)

    def service_status(self, service_id: str, region: str):
        return next((x for x in self.state["service_statuses"] if x["service_id"] == service_id and x["region"] == region), None)

    def ticket(self, ticket_id: str, tenant_id: str):
        return next((x for x in self.state["tickets"] if x["ticket_id"] == ticket_id and x["tenant_id"] == tenant_id), None)