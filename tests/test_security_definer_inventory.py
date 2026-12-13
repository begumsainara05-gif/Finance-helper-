"""Static guardrails for privileged PostgreSQL function definitions.

These checks are a regression aid, not a substitute for manual review of function
owners, grants, call graphs, role membership and runtime database configuration.
"""
from __future__ import annotations

import re
from pathlib import Path


FUNCTION_HEADER = re.compile(
    r"(CREATE(?:\s+OR\s+REPLACE)?\s+FUNCTION\s+"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_.]*)\s*\(.*?\)\s*RETURNS\b"
    r".*?)(?=\bAS\s+\$[A-Za-z_0-9]*\$)",
    re.IGNORECASE | re.DOTALL,
)


def test_every_security_definer_function_has_fixed_search_path_and_public_revocation() -> None:
    sql_files = sorted(Path("database/poc").glob("*.sql"))
    assert sql_files, "Expected the PostgreSQL POC migration directory to exist"

    privileged_functions: list[tuple[Path, str]] = []
    for sql_file in sql_files:
        source = sql_file.read_text(encoding="utf-8")
        for match in FUNCTION_HEADER.finditer(source):
            header = match.group(1)
            if not re.search(r"\bSECURITY\s+DEFINER\b", header, re.IGNORECASE):
                continue

            function_name = match.group("name")
            assert re.search(
                r"\bSET\s+search_path\s*=\s*pg_catalog\s*,\s*finance_helper_poc\b",
                header,
                re.IGNORECASE,
            ), f"{sql_file}: {function_name} must pin search_path to trusted schemas"

            revoke_pattern = (
                r"\bREVOKE\s+ALL\s+ON\s+FUNCTION\s+"
                + re.escape(function_name)
                + r"\s*\([^;]*?\)\s+FROM\s+PUBLIC\s*;"
            )
            assert re.search(revoke_pattern, source, re.IGNORECASE | re.DOTALL), (
                f"{sql_file}: {function_name} must revoke PUBLIC execution"
            )
            privileged_functions.append((sql_file, function_name))

    assert privileged_functions, "Expected at least one reviewed SECURITY DEFINER function"
    assert {
        name for _, name in privileged_functions
    } >= {
        "finance_helper_poc.is_active_org_member",
        "finance_helper_poc.lock_active_client",
        "finance_helper_poc.can_list_active_org_members",
    }, "New or removed privileged functions require an explicit review of this inventory"
