import pytest
from nimbusdesk.agent.orchestrator import AgentOrchestrator


class FakeLLM:
    def __init__(self, responses):
        self.responses = iter(responses)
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

    from nimbusdesk.rag.schemas import AccessContext

    result = await agent.run("Здравствуйте", AccessContext("alice", "aurora", "user"))

    assert result.answer == "Здравствуйте. Чем помочь?"
    assert result.steps == 1
    assert result.tool_calls == []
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

    from nimbusdesk.rag.schemas import AccessContext

    access = AccessContext("alice", "aurora", "user")
    result = await agent.run("Какой лимит загрузки?", access)

    assert result.answer == "Лимит зависит от тарифа."
    assert len(tools.calls) == 1
    assert tools.calls[0][0] == "search_knowledge"
    assert tools.calls[0][2] == access


@pytest.mark.asyncio
async def test_agent_rejects_too_many_tool_calls():
    from nimbusdesk.agent.orchestrator import AgentError
    from nimbusdesk.rag.schemas import AccessContext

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
