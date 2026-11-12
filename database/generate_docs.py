"""Regenerate database/er_diagram.mmd (Mermaid ER diagram) from the SQLAlchemy models.

    python database/generate_docs.py          (run from the repository root)

Render it with the Mermaid CLI:  mmdc -i database/er_diagram.mmd -o docs/diagrams/er_diagram.svg
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.models import Base  # noqa: E402

TYPE_NAMES = {"UUID": "uuid", "VARCHAR": "varchar", "TEXT": "text", "FLOAT": "float", "INTEGER": "int",
              "BIGINT": "bigint", "BOOLEAN": "bool", "DATE": "date", "DATETIME": "timestamptz",
              "JSON": "jsonb", "CHAR": "uuid"}


def type_name(column) -> str:
    name = column.type.__class__.__name__.upper()
    if "DATETIME" in name:
        return "timestamptz"
    if name in ("UUID", "UUID_"):
        return "uuid"
    for key, value in TYPE_NAMES.items():
        if key in name or key in str(column.type).upper():
            return value
    return name.lower()


def main() -> None:
    lines = ["erDiagram"]
    tables = Base.metadata.sorted_tables
    for table in tables:
        lines.append(f"    {table.name} {{")
        for column in table.columns:
            flags = []
            if column.primary_key:
                flags.append("PK")
            if column.foreign_keys:
                flags.append("FK")
            if column.unique and not column.primary_key:
                flags.append("UK")
            lines.append(f"        {type_name(column)} {column.name}" + (f" {','.join(flags)}" if flags else ""))
        lines.append("    }")
    seen = set()
    for table in tables:
        for fk in sorted(table.foreign_keys, key=lambda f: f.parent.name):
            parent = fk.column.table.name
            key = (parent, table.name, fk.parent.name)
            if key in seen:
                continue
            seen.add(key)
            one_to_one = fk.parent.unique
            optional = fk.parent.nullable
            left = "|o" if optional else "||"
            right = "o|" if one_to_one else "o{"
            lines.append(f"    {parent} {left}--{right} {table.name} : \"{fk.parent.name}\"")
    out = ROOT / "database" / "er_diagram.mmd"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {out} ({len(tables)} tables, {len(seen)} relationships)")


if __name__ == "__main__":
    main()
