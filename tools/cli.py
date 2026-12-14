import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import httpx


class Cli:
    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.conversation_id: str | None = None
        self.last_proposal_id: str | None = None

    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}

    async def new_conversation(self) -> None:
        async with httpx.AsyncClient() as client:
            r = await client.post(
                f"{self.base_url}/api/v1/conversations",
                headers=self.headers(),
                json={"title": "CLI chat"},
                timeout=30,
            )
            r.raise_for_status()
            self.conversation_id = r.json()["id"]
        print(f"New conversation: {self.conversation_id}")

    async def send(self, text: str) -> None:
        if not self.conversation_id:
            await self.new_conversation()
        print("\n[agent] ", end="", flush=True)
        sources: list[dict] = []
        tools: list[dict] = []

        async with httpx.AsyncClient(timeout=300) as client:
            async with client.stream("POST", f"{self.base_url}/api/v1/conversations/{self.conversation_id}/chat", headers=self.headers(), json={"content": text}) as response:
                event = None
                async for line in response.aiter_lines():
                    if line.startswith("event: "):
                        event = line[7:].strip()
                    elif line.startswith("data: "):
                        try:
                            payload = json.loads(line[6:])
                        except json.JSONDecodeError:
                            continue
                        if event == "delta":
                            print(payload.get("content", ""), end="", flush=True)
                        elif event == "sources":
                            sources = payload
                        elif event == "tools":
                            tools = payload
                        elif event == "error":
                            print(f"\n[error] {payload}", file=sys.stderr)
                            return
                        elif event == "done":
                            print()
                            if sources:
                                srcs = ", ".join(f"{s['document_id']} v{s['version']}" for s in sources)
                                print(f"Sources: {srcs}")
                            if tools:
                                names = ", ".join(t.get("name", "?") for t in tools)
                                print(f"Tools: {names}")
                            for t in tools:
                                if t.get("name") == "propose_ticket" and t.get("status") == "success":
                                    pid = (t.get("result") or {}).get("proposal_id")
                                    if pid:
                                        self.last_proposal_id = pid
                                        print(f"\nПредложение обращения: {pid}")
                                        print(f"Для подтверждения: /confirm {pid}")
                            return

    async def remember(self, text: str) -> None:
        async with httpx.AsyncClient() as client:
            r = await client.post(f"{self.base_url}/api/v1/memory", headers=self.headers(), json={"content": text}, timeout=30)
            r.raise_for_status()
            print(f"Memory saved: {r.json()}")

    async def list_memory(self) -> None:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"{self.base_url}/api/v1/memory", headers=self.headers(), timeout=30)
            r.raise_for_status()
            memories = r.json()
        if not memories:
            print("(no memories)")
            return
        for m in memories:
            print(f"- {m['memory_id']}: {m['content']} (v{m['version']})")

    async def confirm(self, proposal_id: str) -> None:
        async with httpx.AsyncClient() as client:
            r = await client.post(f"{self.base_url}/api/v1/proposals/{proposal_id}/confirm", headers=self.headers(), timeout=60)
            print(f"HTTP {r.status_code}: {r.text}")
            if r.status_code == 200:
                data = r.json()
                print(f"status={data.get('status')} ticket_id={data.get('ticket_id')} created={data.get('created')}")

    async def run(self) -> None:
        print(f"Connected to {self.base_url}. Commands: /new, /remember <text>, /memories, /confirm <id>, /quit")
        await self.new_conversation()
        while True:
            try:
                line = input("\nYou: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if not line:
                continue
            if line == "/quit":
                return
            if line == "/new":
                await self.new_conversation()
                continue
            if line == "/memories":
                await self.list_memory()
                continue
            if line.startswith("/remember "):
                await self.remember(line[len("/remember "):].strip())
                continue
            if line.startswith("/confirm "):
                await self.confirm(line[len("/confirm "):].strip())
                continue
            await self.send(line)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:8000")
    p.add_argument("--token", required=True)
    args = p.parse_args()
    asyncio.run(Cli(args.base_url, args.token).run())


if __name__ == "__main__":
    main()