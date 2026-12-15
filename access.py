"""Roles and people: which part of the app each person may use.

IMPORTANT: this is a role SIMULATION for the demo, not security. There is no login: the web page tells the
server who is acting (headers X-User / X-Role) and the server enforces the role's permissions for that
request. Anyone who can open the page can pick any user. Real login (SSO) is not built.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).parent
ACCESS_FILE = ROOT / "company_files" / "access.json"

PAGES = {
    "dashboard": "Dashboard", "ask": "Ask Corporate Brain", "agents": "AI Agents", "decision": "Decision Center",
    "action": "Action Center", "memory": "Memory Center", "graph": "Knowledge Graph", "customer": "Customer Memory",
    "learning": "Learning History", "goals": "Goals & Performance", "knowledge": "Company Knowledge",
    "dev": "Development History", "persistence": "Memory Persistence", "demo": "Demo Mode",
    "integrations": "Integrations", "companies": "Companies & folders", "settings": "Settings",
}
SPECIAL = {"approve": "Approve / reject tickets", "manage": "Manage companies, folders, roles and people"}
ALL = list(PAGES) + list(SPECIAL)

DEFAULT = {
    "roles": {
        "admin": ALL,
        "manager": [p for p in PAGES if p not in ("settings", "integrations", "companies")] + ["approve"],
        "staff": ["dashboard", "ask", "decision", "customer", "memory", "knowledge", "learning"],
        "viewer": ["dashboard", "ask", "knowledge"],
    },
    "users": [
        {"name": "Founder (demo)", "role": "admin"},
        {"name": "Operations lead (demo)", "role": "manager"},
        {"name": "Staff member (demo)", "role": "staff"},
        {"name": "Auditor (demo)", "role": "viewer"},
    ],
}


def load() -> dict:
    if ACCESS_FILE.exists():
        try:
            d = json.loads(ACCESS_FILE.read_text(encoding="utf-8"))
            if "roles" in d and "users" in d:
                return d
        except ValueError:
            pass
    return json.loads(json.dumps(DEFAULT))


def save(roles: dict, users: list) -> dict:
    """Validate and store. The admin role always keeps every permission (so nobody can lock themselves out)."""
    clean_roles = {}
    for r, perms in roles.items():
        r = str(r).strip()[:30]
        if not r:
            continue
        clean_roles[r] = [p for p in perms if p in ALL]
    clean_roles["admin"] = ALL
    clean_users = []
    for u in users:
        name = " ".join(str(u.get("name", "")).split())[:40]
        role = u.get("role")
        if name and role in clean_roles:
            clean_users.append({"name": name, "role": role})
    if not any(u["role"] == "admin" for u in clean_users):
        raise ValueError("at least one person must have the admin role")
    ACCESS_FILE.parent.mkdir(exist_ok=True)
    data = {"roles": clean_roles, "users": clean_users}
    ACCESS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def can(role: str, any_of: set[str] | None) -> bool:
    """True if `role` has at least one of the permissions in any_of (None = open to everyone)."""
    if any_of is None:
        return True
    perms = set(load()["roles"].get(role, []))
    return bool(perms & any_of)
