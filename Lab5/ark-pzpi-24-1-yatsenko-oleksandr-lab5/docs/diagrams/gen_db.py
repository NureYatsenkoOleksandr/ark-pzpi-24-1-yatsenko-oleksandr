"""Generate PlantUML diagrams of the database structure directly from the ORM models."""
import os
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent.parent / "server"))
os.environ.setdefault("JWT_SECRET", "x" * 32)
from app.models import Base  # noqa: E402

GROUPS = {
    "db_core": ["users", "carriers", "handoff_points", "shipments", "seals", "handoffs", "journal_entries"],
    "db_telemetry": ["shipments", "devices", "device_bindings", "telemetry_batches", "sensor_events",
                     "temperature_readings", "violations"],
    "db_claims": ["claims", "claim_violations", "act_drafts", "violations", "violation_daily", "route_archives",
                  "system_settings", "audit_log"],
}
BRIEF = {("db_telemetry", "shipments"), ("db_claims", "violations")}
for name, tables in GROUPS.items():
    lines = ["@startuml", "!include style.iuml", "hide circle", "hide methods", "skinparam linetype ortho"]
    links = []
    for table_name in tables:
        table = Base.metadata.tables[table_name]
        lines.append(f"entity {table_name} {{")
        for c in table.columns:
            marks = (["PK"] if c.primary_key else []) + (["FK"] if c.foreign_keys else [])
            if (name, table_name) in BRIEF and not marks:
                continue
            kind = c.type.compile().split("(")[0].lower() if "JSONB" not in repr(c.type) else "jsonb"
            kind = {"double precision": "float", "datetime": "timestamptz", "timestamp": "timestamptz"}.get(kind, kind)
            if c.unique:
                marks.append("UQ")
            lines.append(f"  {'' if c.nullable else '* '}{c.name} : {kind}{' <<' + ','.join(marks) + '>>' if marks else ''}")
            if c.primary_key and not c.foreign_keys:
                lines.append("  --")
            for fk in c.foreign_keys:
                target = fk.column.table.name
                if target in tables and target != table_name:
                    one = "|o" if c.nullable else "||"
                    links.append((target, one, table_name))
        lines.append("}")
    lines += [f"{a} {one}--o{{ {b}" for a, one, b in dict.fromkeys(links)] + ["@enduml"]
    (here / f"{name}.puml").write_text("\n".join(lines) + "\n", "utf-8")
