"""Corporate Brain CLI.

  python agent.py load                      remember data/*.md in Cognee
  python agent.py ask "<order situation>"   recall from Cognee, then decide ALLOW / HOLD
  python agent.py recall "<question>"       any question about company memory (customers, meetings, decisions...)
  python agent.py relations "<name>"        Relationship Memory: how a customer/employee/product/event connects
  python agent.py feedback "<correction>"   Feedback Memory: store a correction/result; later answers use it
  python agent.py goals ["<focus>"]         Goal Memory: company goals and what supports or conflicts with them
  python agent.py remember --type T "<text>"  store a typed note (relationship|feedback|goal|decision|...)
  python agent.py why "<question>"          how was the app built? answers from build-history checkpoints
  python agent.py forget                    delete the tenant's memory

Add --tenant NAME (default "demo") to use another tenant's isolated dataset.
Add --dev-lexical to `ask` for DEV-ONLY plumbing tests (keyword recall, NO LLM, no decision).

The decision is made by the LLM from the recalled Cognee text ONLY. No company rule
lives in this file: if Cognee has no relevant memory, the agent must say so.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

import brain  # loads .env, configures Cognee storage
from brain import ROOT

TICKETS_DIR = ROOT / "tickets"

# The prompt carries NO company knowledge; it only says where the rules come from.
SYSTEM_PROMPT = (
    "You are an operations agent. Decide what to do about the order situation using ONLY "
    "the company memory provided. If the memory does not cover the situation, say so and "
    "choose HOLD. Do not use outside knowledge. Reply with a decision (ALLOW or HOLD), a "
    "short reason grounded in the memory, and, if HOLD, a review-ticket title and a "
    "description, both taken from what the memory says to do when holding."
)


class Decision(BaseModel):
    decision: Literal["ALLOW", "HOLD"]
    reason: str
    ticket_title: str = ""  # filled from the recalled procedure when HOLD
    ticket_description: str = ""


WHY_PROMPT = (
    "You explain how this app was built. Answer the question using ONLY the build-history "
    "excerpts provided. If they do not answer it, say so. Do not use outside knowledge. "
    "In checkpoint_ids list only IDs that appear in the excerpts and support your answer."
)


class WhyAnswer(BaseModel):
    answer: str
    checkpoint_ids: list[str] = []


async def why(tenant: str, question: str) -> tuple[str, list[str]]:
    memory = await brain.recall(tenant, question, kind="checkpoints")
    if not memory["texts"]:
        raise SystemExit("No build history recalled from Cognee. Run `python agent.py load` first.")
    from cognee.infrastructure.llm.LLMGateway import LLMGateway

    prompt = "BUILD HISTORY:\n" + "\n---\n".join(memory["texts"]) + f"\n\nQUESTION:\n{question}"
    out = await LLMGateway.acreate_structured_output(
        text_input=prompt, system_prompt=WHY_PROMPT, response_model=WhyAnswer
    )
    # Only IDs that were really recalled may be cited.
    ids = [i for i in out.checkpoint_ids if i in memory["checkpoint_ids"]]
    return out.answer, ids


RECALL_PROMPT = (
    "You answer questions about the company using ONLY the company memory provided. "
    "If the memory does not contain the answer, say you do not know. Do not use outside knowledge."
)


class MemoryAnswer(BaseModel):
    answer: str


async def answer_from_memory(tenant: str, question: str, system_prompt: str = RECALL_PROMPT) -> tuple[str, list[str]]:
    memory = await brain.recall(tenant, question)
    if not memory["texts"]:
        raise SystemExit("No memory recalled from Cognee. Run `python agent.py load` first.")
    from cognee.infrastructure.llm.LLMGateway import LLMGateway

    prompt = "COMPANY MEMORY:\n" + "\n---\n".join(memory["texts"]) + f"\n\nQUESTION:\n{question}"
    out = await LLMGateway.acreate_structured_output(
        text_input=prompt, system_prompt=system_prompt, response_model=MemoryAnswer
    )
    return out.answer, memory["sources"]


RELATIONS_PROMPT = (
    "From ONLY the company memory provided, list how the given person, product, employee or event "
    "is connected to other customers, employees, products, suppliers and events. Return one row per "
    "connection with: entity, kind, relationship (short phrase) and detail (what the memory says). "
    "Return no rows if the memory shows no connections. Do not invent connections."
)
GOALS_PROMPT = (
    "From ONLY the company memory provided, state the company's goals, vision and intentions, who owns "
    "each, and which recorded decisions, events or feedback support or conflict with them. "
    "If the memory records no goals, say so."
)


class Relation(BaseModel):
    entity: str  # the other customer / employee / product / event
    kind: str  # customer, employee, product, event, supplier, document ...
    relationship: str  # how it is connected to the asked entity
    detail: str  # what the memory says about this connection


class RelationTable(BaseModel):
    rows: list[Relation] = []


async def relations(tenant: str, entity: str) -> tuple[list[Relation], list[str]]:
    """Relationship Memory: a table of how an entity connects to others (Cognee graph context)."""
    question = f"Everything connected to: {entity}"
    memory = await brain.recall(tenant, question)
    if not memory["texts"]:
        raise SystemExit("No memory recalled from Cognee. Run `python agent.py load` first.")
    from cognee.infrastructure.llm.LLMGateway import LLMGateway

    prompt = "COMPANY MEMORY:\n" + "\n---\n".join(memory["texts"]) + f"\n\nENTITY:\n{entity}"
    out = await LLMGateway.acreate_structured_output(
        text_input=prompt, system_prompt=RELATIONS_PROMPT, response_model=RelationTable
    )
    return out.rows, memory["sources"]


async def goals(tenant: str, focus: str = "") -> tuple[str, list[str]]:
    """Goal Memory: company goals and what supports or conflicts with them."""
    return await answer_from_memory(tenant, f"company goals vision intentions {focus}".strip(), GOALS_PROMPT)


async def ask(tenant: str, situation: str) -> tuple[Decision, dict]:
    memory = await brain.recall(tenant, situation)
    if not memory["texts"]:
        raise SystemExit("No memory recalled from Cognee. Run `python agent.py load` first.")
    from cognee.infrastructure.llm.LLMGateway import LLMGateway

    prompt = "COMPANY MEMORY:\n" + "\n---\n".join(memory["texts"]) + f"\n\nORDER SITUATION:\n{situation}"
    decision = await LLMGateway.acreate_structured_output(
        text_input=prompt, system_prompt=SYSTEM_PROMPT, response_model=Decision
    )
    return decision, memory


def write_ticket(decision: Decision, situation: str, sources: list[str]) -> str:
    TICKETS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = TICKETS_DIR / f"ticket_{stamp}.json"
    path.write_text(
        json.dumps(
            {
                "title": decision.ticket_title,
                "description": decision.ticket_description,
                "situation": situation,
                "reason": decision.reason,
                "memory_sources": sources,
                "status": "open",
                "created_utc": stamp,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return str(path.relative_to(ROOT))


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("command", choices=["load", "ask", "recall", "relations", "feedback", "goals", "remember", "why", "forget"])
    p.add_argument("situation", nargs="?", help="order situation (for `ask`) or question (for `why`)")
    p.add_argument("--tenant", default="demo")
    p.add_argument("--type", default="semantic", choices=brain.MEMORY_TYPES, help="memory type for `remember`")
    p.add_argument("--dev-lexical", action="store_true", help="DEV ONLY: keyword recall, no LLM")
    a = p.parse_args()

    if a.command == "load":
        files = await brain.load(a.tenant)
        print(f"Remembered {len(files)} file(s): {', '.join(files)}")
        print(f"Datasets: '{brain.dataset_name(a.tenant)}' (docs), '{brain.dataset_name(a.tenant, 'checkpoints')}' (checkpoint_*.md)")
    elif a.command == "forget":
        done = await brain.forget(a.tenant)
        print(f"Forgot dataset(s): {', '.join(done)}")
    elif a.command in ("relations", "feedback", "goals", "remember"):
        if a.command == "goals":
            answer, sources = await goals(a.tenant, a.situation or "")
        else:
            if not a.situation:
                p.error(f"`{a.command}` needs text")
            if a.command == "relations":
                rows, sources = await relations(a.tenant, a.situation)
                answer = "\n".join(f"- {r.entity} [{r.kind}] -- {r.relationship}: {r.detail}" for r in rows) or "(no connections in memory)"
            else:
                mtype = "feedback" if a.command == "feedback" else a.type
                print("Remembered as", await brain.add_note(a.tenant, a.situation, mtype))
                return
        print(f"Answer: {answer}")
        print("Memory sources:", ", ".join(sources) or "(none)")
    elif a.command == "recall":
        if not a.situation:
            p.error("`recall` needs a question")
        answer, sources = await answer_from_memory(a.tenant, a.situation)
        print(f"Answer: {answer}")
        print("Memory sources:", ", ".join(sources) or "(none)")
    elif a.command == "why":
        if not a.situation:
            p.error("`why` needs a question")
        answer, ids = await why(a.tenant, a.situation)
        print(f"Answer: {answer}")
        print("Checkpoint IDs:", ", ".join(ids) or "(none)")
    else:
        if not a.situation:
            p.error("`ask` needs the order situation text")
        if a.dev_lexical:  # DEV ONLY plumbing check: no LLM, no decision
            mem = await brain.recall(a.tenant, a.situation, dev_lexical=True)
            print("[DEV-ONLY lexical recall, no LLM, no decision]")
            print("Memory sources:", ", ".join(mem["sources"]) or "(none)")
            for t in mem["texts"]:
                print("-", re.sub(r"\s+", " ", t)[:200])
            return
        decision, mem = await ask(a.tenant, a.situation)
        print(f"Decision: {decision.decision}")
        print(f"Reason:   {decision.reason}")
        print("Memory sources:", ", ".join(mem["sources"]) or "(none)")
        if decision.decision == "HOLD":
            print("Review ticket written:", write_ticket(decision, a.situation, mem["sources"]))


if __name__ == "__main__":
    asyncio.run(main())
