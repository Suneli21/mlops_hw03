import pytest
from nimbusdesk.agent.orchestrator import AgentError, AgentOrchestrator
from nimbusdesk.rag.schemas import AccessContext


class FakeLLM:
    def __init__(self, responses):
        self.responses = iter([r if isinstance(r, tuple) else (r, {"prompt_tokens": 10, "completion_tokens": 5}) for r in responses])
        self.calls = []

    async def complete(self, messages, tools=None):
        self.calls.append(messages)
        return next(self.responses)


class FakeTools:
    def __init__(self):
        self.calls = []

    async def execute(self, name, raw_arguments, access):
        self.calls.append((name, raw_arguments, access))
        return {"results": []}


@pytest.mark.asyncio
async def test_agent_returns_final_answer():
    llm = FakeLLM([{"content": "Здравствуйте. Чем помочь?", "tool_calls": []}])
    tools = FakeTools()
    agent = AgentOrchestrator(llm, tools)

    access = AccessContext("alice", "aurora", "user")
    result = await agent.run("Здравствуйте", access)

    assert result.answer == "Здравствуйте. Чем помочь?"
    assert result.steps == 1
    assert result.tool_calls == []
    assert result.llm_calls == 1
    assert result.prompt_tokens == 10
    assert result.completion_tokens == 5
    assert tools.calls == []


@pytest.mark.asyncio
async def test_agent_executes_tool_and_returns_answer():
    llm = FakeLLM([
        {
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "search_knowledge",
                        "arguments": '{"query":"лимит загрузки"}',
                    },
                }
            ],
        },
        {
            "content": "Лимит зависит от тарифа.",
            "tool_calls": [],
        },
    ])
    tools = FakeTools()
    agent = AgentOrchestrator(llm, tools)
    access = AccessContext("alice", "aurora", "user")
    result = await agent.run("Какой лимит загрузки?", access)

    assert result.answer == "Лимит зависит от тарифа."
    assert result.steps == 2
    assert result.llm_calls == 2
    assert len(tools.calls) == 1
    assert tools.calls[0][0] == "search_knowledge"
    assert tools.calls[0][2] == access
    assert result.sources == []


@pytest.mark.asyncio
async def test_agent_rejects_too_many_tool_calls():
    llm = FakeLLM([
        {
            "content": None,
            "tool_calls": [
                {
                    "id": f"call_{i}",
                    "type": "function",
                    "function": {
                        "name": "search_knowledge",
                        "arguments": '{"query":"test"}',
                    },
                }
                for i in range(20)
            ],
        }
    ])
    
    agent = AgentOrchestrator(llm, FakeTools())

    with pytest.raises(AgentError, match="Tool call limit"):
        await agent.run("test", AccessContext("alice", "aurora", "user"))


@pytest.mark.asyncio
async def test_agent_rejects_empty_message():
    llm = FakeLLM([])
    agent = AgentOrchestrator(llm, FakeTools())

    with pytest.raises(ValueError, match="Message must not be empty"):
        await agent.run("   ", AccessContext("alice", "aurora", "user"))


@pytest.mark.asyncio
async def test_agent_collects_sources_from_search_knowledge():
    llm = FakeLLM([
        {
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "search_knowledge",
                        "arguments": '{"query":"upload"}',
                    },
                }
            ],
        },
        {"content": "Готово.", "tool_calls": []},
    ])

    class SearchTools(FakeTools):
        async def execute(self, name, raw_arguments, access):
            self.calls.append((name, raw_arguments, access))
            return {
                "results": [
                    {
                        "document_id": "upload_limits",
                        "version": 2,
                        "chunk_id": "upload_limits:v2:c0",
                        "title": "upload_limits",
                        "text": "Team 1024 МиБ",
                        "scope": "public",
                        "tenant_id": None,
                        "source_kind": "manual",
                        "score": 0.9,
                    }
                ]
            }

    tools = SearchTools()
    agent = AgentOrchestrator(llm, tools)
    result = await agent.run("Лимит?", AccessContext("alice", "aurora", "user"))

    assert result.sources == [{"document_id": "upload_limits", "version": 2}]