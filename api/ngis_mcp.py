"""MCP server for NGIS: lets an AI assistant answer "what is late?" questions.

Read-only, and deliberately blind to personal data: whatever an assistant
sees is sent to its provider, so only case numbers, categories and dates are
returned. No names, phone numbers, villages, summaries or letter text.

    pip install -r requirements-mcp.txt
    NGIS_URL=http://localhost:8000 NGIS_USERNAME=sdo.hilsa NGIS_PASSWORD=… python ngis_mcp.py
"""
from __future__ import annotations

import os

import httpx

SAFE = ("case_no", "status", "priority", "category", "department", "due_on", "days_left", "expect_by")


def safe(case: dict) -> dict:
    """Allow-list, so a field added to the API later stays private by default."""
    return {k: case[k] for k in SAFE if case.get(k) is not None}


def _get(path: str):
    with httpx.Client(base_url=os.environ.get("NGIS_URL", "http://localhost:8000"), timeout=60) as c:
        r = c.post("/api/auth/login", json={"username": os.environ["NGIS_USERNAME"],
                                            "password": os.environ["NGIS_PASSWORD"]})
        if r.status_code != 200:
            raise RuntimeError(f"NGIS login failed ({r.status_code})")
        # Sent by hand: a Secure cookie would otherwise be dropped on http://localhost.
        r = c.get(path, headers={"Cookie": "ngis_session=" + r.cookies["ngis_session"]})
        r.raise_for_status()
        return r.json()


def office_summary() -> dict:
    """Counts for the office: open cases, overdue, due soon, waiting for a human check."""
    return _get("/api/summary")


def cases_due() -> list[dict]:
    """Open cases that are late or due in the next 3 days, up to 50."""
    return [safe(x) for x in _get("/api/letters?view=today&limit=50")]


def cases_without_reply() -> list[dict]:
    """Cases where the office wrote to an officer and the reply is overdue."""
    return [safe(x) for x in _get("/api/followups/late")]


if __name__ == "__main__":
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("ngis")
    for tool in (office_summary, cases_due, cases_without_reply):
        server.tool()(tool)
    server.run()
