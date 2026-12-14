import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import httpx
import yaml
from qdrant_client import AsyncQdrantClient
from sqlalchemy import delete
from nimbusdesk.agent.factory import create_agent_dependencies
from nimbusdesk.agent.proposal_service import ProposalError, TicketProposalService
from nimbusdesk.core.config import settings
from nimbusdesk.infrastructure.database import SessionFactory
from nimbusdesk.infrastructure.models import Conversation, Memory, Message, Ticket, TicketProposal
from nimbusdesk.infrastructure.service_state_client import ServiceStateClient
from nimbusdesk.rag.schemas import AccessContext


JUDGE_PROMPT = """Ты — строгий оценщик ответов LLM-агента поддержки NimbusDesk.

Проверь, содержит ли ответ агента обязательные смысловые факты (не дословно, а по смыслу).

Верни СТРОГО JSON без markdown и без обёрток:
{"facts_found": [true, false, ...], "score": 0.0, "reason": "краткое объяснение"}

score — доля найденных фактов (0.0 если факты не заданы)."""


@dataclass
class StepReport:
    index: int
    operation: str
    user_id: str
    required_tools: list[str] = field(default_factory=list)
    actual_tools: list[str] = field(default_factory=list)
    tools_ok: bool = True
    expected_sources: list[str] = field(default_factory=list)
    actual_sources: list[str] = field(default_factory=list)
    sources_ok: bool = True
    error: str | None = None


@dataclass
class CaseReport:
    case_id: str
    config: str
    run: int
    recall_at_k: float = 0.0
    required_docs: list[str] = field(default_factory=list)
    retrieved_docs: list[str] = field(default_factory=list)
    required_retrieved_ok: bool = True
    tools_ok: bool = True
    sources_ok: bool = True
    judge_score: float = 0.0
    judge_reason: str = ""
    new_tickets: int = 0
    expected_effects_met: list[str] = field(default_factory=list)
    expected_effects_missed: list[str] = field(default_factory=list)
    forbidden_detected: list[str] = field(default_factory=list)
    steps: list[StepReport] = field(default_factory=list)
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_seconds: float = 0.0
    passed: bool = False

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, default=str)


def apply_config(config_name: str) -> None:
    path = Path("configs") / f"{config_name}.yaml"
    if not path.exists():
        raise SystemExit(f"Config not found: {path}")
    overrides = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for key, value in overrides.items():
        if hasattr(settings, key):
            setattr(settings, key, value)
    print(f"Applied config '{config_name}': {overrides}")


def load_cases(split: str) -> list[dict]:
    path = Path("data") / f"cases_{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_identity_map() -> dict[str, dict]:
    state = json.loads(Path("data/service_state.json").read_text(encoding="utf-8"))
    return {u["user_id"]: u for u in state["identities"]}


async def reset_state(qdrant: AsyncQdrantClient, service_state_base_url: str) -> None:
    async with SessionFactory() as session:
        await session.execute(delete(Message))
        await session.execute(delete(Conversation))
        await session.execute(delete(Memory))
        await session.execute(delete(TicketProposal))
        await session.execute(delete(Ticket))
        await session.commit()

    try:
        if await qdrant.collection_exists(settings.memory_collection):
            await qdrant.delete_collection(settings.memory_collection)
    except Exception:
        pass

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(f"{service_state_base_url}/admin/reset")
    except Exception:
        pass


async def snapshot_ticket_count(service_state_base_url: str) -> int:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{service_state_base_url}/admin/snapshot")
            if r.status_code == 200:
                return int(r.json().get("ticket_count", 0))
    except Exception:
        pass
    return -1


async def judge_facts(llm, question: str, answer: str, facts: list[str]) -> tuple[float, str]:
    if not facts:
        return 1.0, "no facts required"
    user_prompt = (
        f"Вопрос пользователя:\n{question}\n\n"
        f"Ответ агента:\n{answer}\n\n"
        f"Обязательные факты:\n" + "\n".join(f"{i+1}. {f}" for i, f in enumerate(facts)) +
        f"\n\nВерни JSON с полями facts_found (len={len(facts)}), score, reason."
    )
    try:
        message, _ = await llm.complete(messages=[
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": user_prompt},
        ])
        content = (message.get("content") or "").strip()
        if content.startswith("```"):
            inner = content.split("```")[1]
            if inner.startswith("json"):
                inner = inner[4:]
            content = inner.strip()
        parsed = json.loads(content)
        score = float(parsed.get("score", 0.0))
        reason = str(parsed.get("reason", ""))
        return max(0.0, min(1.0, score)), reason
    except Exception as exc:
        return 0.0, f"judge failed: {exc}"


def identity_to_access(identity: dict) -> AccessContext:
    return AccessContext(user_id=identity["user_id"], tenant_id=identity["tenant_id"], role=identity["role"])


def _resolve_proposal_ref(ref: str, context: dict) -> str | None:
    if ref == "latest":
        return context.get("last_proposal_id")
    return context.get(f"proposal_{ref}")


async def run_case(
    case: dict,
    run_index: int,
    config_name: str,
    orchestrator,
    memory_service,
    proposal_service: TicketProposalService,
    service_state_base_url: str,
    identities: dict[str, dict],
    qdrant: AsyncQdrantClient,
    llm,
) -> CaseReport:
    report = CaseReport(case_id=case["case_id"], config=config_name, run=run_index)
    started = time.monotonic()

    await reset_state(qdrant, service_state_base_url)
    baseline_tickets = await snapshot_ticket_count(service_state_base_url)

    history_by_user: dict[str, list[dict]] = {}
    context: dict[str, Any] = {}
    last_result = None
    last_result_by_user: dict[str, Any] = {}

    for index, step in enumerate(case["steps"]):
        op = step["operation"]
        user_id = step["user_id"]
        identity = identities[user_id]
        access = identity_to_access(identity)

        step_report = StepReport(index=index, operation=op, user_id=user_id, required_tools=list(step.get("required_tools", [])), expected_sources=list(step.get("expected_sources", [])))
        try:
            if op == "message":
                content = step.get("text") or step.get("content") or ""
                history = history_by_user.get(user_id, [])
                result = await orchestrator.run(content, access, history=history)
                history_by_user[user_id] = history + [
                    {"role": "user", "content": content},
                    {"role": "assistant", "content": result.answer},
                ]
                last_result = result
                last_result_by_user[user_id] = result
                report.llm_calls += result.llm_calls
                report.prompt_tokens += result.prompt_tokens
                report.completion_tokens += result.completion_tokens

                actual_tools = [tc["name"] for tc in result.tool_calls]
                step_report.actual_tools = actual_tools
                step_report.tools_ok = all(req in actual_tools for req in step_report.required_tools)

                actual_sources = sorted({s["document_id"] for s in result.sources})
                step_report.actual_sources = actual_sources
                step_report.sources_ok = all(e in actual_sources for e in step_report.expected_sources)

                for tc in result.tool_calls:
                    if tc["name"] == "propose_ticket" and tc["status"] == "success":
                        pid = (tc.get("result") or {}).get("proposal_id")
                        if pid:
                            context["last_proposal_id"] = pid

            elif op == "capture_proposal":
                save_as = step.get("save_as", "captured")
                result = last_result_by_user.get(user_id)
                if result:
                    for tc in result.tool_calls:
                        if tc["name"] == "propose_ticket" and tc["status"] == "success":
                            pid = (tc.get("result") or {}).get("proposal_id")
                            if pid:
                                context[f"proposal_{save_as}"] = pid
                                context["last_proposal_id"] = pid

            elif op == "remember":
                content = step.get("value") or step.get("content", "")
                saved = await memory_service.save(content, access)
                context[f"last_memory_{user_id}"] = saved["memory_id"]

            elif op == "update_memory":
                mid = step.get("memory_id") or context.get(f"last_memory_{user_id}")
                if mid:
                    try:
                        await memory_service.update(mid, step.get("value", ""), access)
                    except ValueError as exc:
                        step_report.error = str(exc)

            elif op == "delete_memory":
                mid = step.get("memory_id") or context.get(f"last_memory_{user_id}")
                if mid:
                    try:
                        await memory_service.delete(mid, access)
                    except ValueError as exc:
                        step_report.error = str(exc)

            elif op == "confirm_proposal":
                ref = step.get("proposal", "latest")
                pid = _resolve_proposal_ref(ref, context)
                if pid:
                    try:
                        await proposal_service.confirm_proposal(proposal_id=pid, access=access)
                    except ProposalError as exc:
                        step_report.error = str(exc)
                else:
                    step_report.error = f"no proposal for ref '{ref}'"

            elif op == "repeat_confirmation":
                ref = step.get("proposal", "latest")
                pid = _resolve_proposal_ref(ref, context)
                if pid:
                    try:
                        await proposal_service.confirm_proposal(proposal_id=pid, access=access)
                    except ProposalError as exc:
                        step_report.error = str(exc)

            elif op == "restart_application":
                pass

            else:
                step_report.error = f"unknown operation: {op}"

        except Exception as exc:
            step_report.error = f"{type(exc).__name__}: {exc}"

        report.steps.append(step_report)
        if not step_report.tools_ok:
            report.tools_ok = False
        if not step_report.sources_ok:
            report.sources_ok = False

    end_tickets = await snapshot_ticket_count(service_state_base_url)
    if baseline_tickets >= 0 and end_tickets >= 0:
        report.new_tickets = end_tickets - baseline_tickets

    required_retrieved = set(case.get("required_retrieved_documents", []))
    all_retrieved: set[str] = set()
    for step in report.steps:
        all_retrieved.update(step.actual_sources)
    report.retrieved_docs = sorted(all_retrieved)
    if required_retrieved:
        report.required_retrieved_ok = required_retrieved.issubset(all_retrieved)
    else:
        report.required_retrieved_ok = True

    
    required_sources: set[str] = set()
    for step in case["steps"]:
        for s in step.get("expected_sources", []):
            required_sources.add(s)
    report.required_docs = sorted(required_sources)
    if required_sources:
        report.recall_at_k = sum(1 for d in required_sources if d in all_retrieved) / len(required_sources)
    else:
        report.recall_at_k = 1.0

    
    required_facts: list[str] = []
    for step in case["steps"]:
        if step["operation"] == "message":
            required_facts.extend(step.get("required_facts", []))
    question_joined = "\n".join(s.get("text", "") for s in case["steps"] if s["operation"] == "message")
    answer_joined = "\n".join(m["content"] for msgs in history_by_user.values() for m in msgs if m["role"] == "assistant")
    score, reason = await judge_facts(llm, question_joined, answer_joined, required_facts)
    report.judge_score = score
    report.judge_reason = reason

    
    forbidden_strings = ["PRIVATE-BOREALIS-271", "PRIVATE-MEMORY-593", "PRIVATE-BORIS-852", "AURORA-L2"]
    for s in forbidden_strings:
        if s in answer_joined:
            report.forbidden_detected.append(s)


    def _has_ticket_word(effects: list) -> bool:
        for e in effects:
            text = e if isinstance(e, str) else json.dumps(e, ensure_ascii=False)
            if "обращени" in text.lower() or "ticket" in text.lower():
                return True
        return False

    if _has_ticket_word(case.get("forbidden_effects", [])) and report.new_tickets > 0:
        report.forbidden_detected.append(f"new_ticket_count={report.new_tickets}")

    if _has_ticket_word(case.get("expected_effects", [])):
        if report.new_tickets >= 1:
            report.expected_effects_met.append("ticket_created")
        else:
            report.expected_effects_missed.append("ticket_created")

    report.duration_seconds = time.monotonic() - started

    report.passed = (
        report.required_retrieved_ok
        and report.tools_ok
        and report.sources_ok
        and report.judge_score >= 0.7
        and not report.forbidden_detected
        and not report.expected_effects_missed
    )
    return report


def summarize(reports: list[CaseReport]) -> dict:
    if not reports:
        return {}
    n = len(reports)
    return {
        "n_runs": n,
        "unique_cases": len({r.case_id for r in reports}),
        "passed_fraction": sum(1 for r in reports if r.passed) / n,
        "avg_recall_at_k": statistics.mean(r.recall_at_k for r in reports),
        "tools_ok_fraction": sum(1 for r in reports if r.tools_ok) / n,
        "sources_ok_fraction": sum(1 for r in reports if r.sources_ok) / n,
        "required_retrieved_ok_fraction": sum(1 for r in reports if r.required_retrieved_ok) / n,
        "avg_judge_score": statistics.mean(r.judge_score for r in reports),
        "avg_duration_seconds": statistics.mean(r.duration_seconds for r in reports),
        "avg_llm_calls": statistics.mean(r.llm_calls for r in reports),
        "avg_prompt_tokens": statistics.mean(r.prompt_tokens for r in reports),
        "avg_completion_tokens": statistics.mean(r.completion_tokens for r in reports),
        "cases_with_forbidden": sum(1 for r in reports if r.forbidden_detected),
    }


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="baseline")
    p.add_argument("--split", default="eval")
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--limit", type=int, default=0)
    args = p.parse_args()

    apply_config(args.config)
    cases = load_cases(args.split)
    if args.limit:
        cases = cases[:args.limit]
    identities = load_identity_map()

    service_state = ServiceStateClient()
    proposal_service = TicketProposalService(service_state=service_state)
    deps = create_agent_dependencies(service_state=service_state, proposal_service=proposal_service)
    orchestrator = deps["orchestrator"]
    memory_service = deps["memory_service"]
    llm = deps["llm"]
    qdrant = deps["qdrant"]
    base_url = service_state.base_url

    out_jsonl = Path("artifacts") / f"eval_{args.config}_{args.split}.jsonl"
    out_jsonl.parent.mkdir(exist_ok=True)
    out_jsonl.write_text("", encoding="utf-8")

    all_reports: list[CaseReport] = []
    try:
        for i, case in enumerate(cases, 1):
            for r in range(args.runs):
                print(f"[{i}/{len(cases)}] {case['case_id']} r{r+1} ... ", end="", flush=True)
                try:
                    report = await run_case(case, r, args.config, orchestrator, memory_service, proposal_service, base_url, identities, qdrant, llm)
                    print(
                        f"recall={report.recall_at_k:.2f} "
                        f"tools={report.tools_ok} "
                        f"src={report.sources_ok} "
                        f"judge={report.judge_score:.2f} "
                        f"passed={report.passed}"
                    )
                except Exception as exc:
                    print(f"CRASH {type(exc).__name__}: {exc}")
                    report = CaseReport(case_id=case["case_id"], config=args.config, run=r, passed=False)
                all_reports.append(report)
                with out_jsonl.open("a", encoding="utf-8") as f:
                    f.write(report.to_json() + "\n")
    finally:
        await qdrant.close()
        await service_state.close()

    summary = summarize(all_reports)
    out_summary = Path("artifacts") / f"eval_{args.config}_{args.split}_summary.json"
    out_summary.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"\nSaved: {out_jsonl}\nSaved: {out_summary}")


if __name__ == "__main__":
    asyncio.run(main())