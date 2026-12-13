import json
import secrets
from pathlib import Path

state = json.loads(Path("data/service_state.json").read_text(encoding="utf-8"))
lines: list[str] = []
rows: list[tuple[str, str, str, str]] = []

for ident in state["identities"]:
    token = "tok_" + secrets.token_urlsafe(24)
    lines.append(f"{token}:{ident['tenant_id']}:{ident['user_id']}:{ident['role']}")
    rows.append((ident["user_id"], ident["tenant_id"], ident["role"], token))

print("AUTH_TOKENS=" + ",".join(lines))
print()
print("# Cheatsheet (не коммитить):")
for user_id, tenant_id, role, token in rows:
    print(f"# {user_id:14s} tenant={tenant_id:10s} role={role:8s} token={token}")