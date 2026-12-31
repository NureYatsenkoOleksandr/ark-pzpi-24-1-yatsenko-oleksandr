"""Generate docs/openapi.json and docs/api.md from the server code: python gen_docs.py"""

import json
import os
from collections import defaultdict
from pathlib import Path

# The application requires a secret at startup, but it is not used here.
os.environ.setdefault("JWT_SECRET", "x" * 32)

from app.main import API_PREFIX, app  # noqa: E402

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"
INTERNAL_SCHEMAS = {"HTTPValidationError", "ValidationError"}
EMPTY = "—"

INTRODUCTION = """# Специфікація ParcelPass API

Тип API: REST, формат JSON, базовий шлях `/api/v1`. Час передається в ISO 8601 (UTC), \
пристрій надсилає Unix-час.
Повна машинозчитувана специфікація: `openapi.json`; інтерактивна: `/docs` на запущеному сервері.

Користувач автентифікується заголовком `Authorization: Bearer <токен>`, датчик — заголовками \
`X-Device-Serial` і `X-Device-Key`.

Помилка предметної області: `{"error": {"code": "...", "message": "..."}}`. \
Помилка формату запиту: 422 з полем `detail`.

Перелік на кілька записів приймає `limit` (1–200) та `offset` і повертає `{items, total}`.
"""
TABLE_HEADER = """| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|"""


def main() -> None:
    spec = app.openapi()
    openapi_json = json.dumps(spec, ensure_ascii=False, indent=1) + "\n"
    (DOCS_DIR / "openapi.json").write_text(openapi_json, "utf-8")

    sections = [INTRODUCTION, *_operation_sections(spec["paths"]), "## Схеми\n"]
    sections += _schema_sections(spec["components"]["schemas"])
    (DOCS_DIR / "api.md").write_text("\n".join(sections), "utf-8")


def _operation_sections(paths: dict) -> list[str]:
    rows_by_tag = defaultdict(list)
    for path, operations in paths.items():
        for method, operation in operations.items():
            rows_by_tag[operation["tags"][0]].append(_operation_row(method, path, operation))
    return [
        "\n".join([f"## {tag}\n", TABLE_HEADER, *rows]) + "\n" for tag, rows in rows_by_tag.items()
    ]


def _operation_row(method: str, path: str, operation: dict) -> str:
    query_names = [p["name"] for p in operation.get("parameters", []) if p["in"] == "query"]
    success_code = next(code for code in operation["responses"] if code.startswith("2"))
    cells = [
        method.upper(),
        f"`{path.removeprefix(API_PREFIX)}`",
        operation["summary"],
        ", ".join(query_names) or EMPTY,
        _body_type(operation.get("requestBody", {})),
        f"{success_code} {_body_type(operation['responses'][success_code])}",
    ]
    return f"| {' | '.join(cells)} |"


def _schema_sections(schemas: dict) -> list[str]:
    sections = []
    for name, schema in schemas.items():
        if name in INTERNAL_SCHEMAS:
            continue
        if "enum" in schema:
            values = ", ".join(f"`{value}`" for value in schema["enum"])
            sections.append(f"**{name}**: {values}\n")
        else:
            fields = _field_lines(schema)
            sections.append("\n".join([f"**{_display_name(name)}**\n", *fields]) + "\n")
    return sections


def _field_lines(schema: dict) -> list[str]:
    required = schema.get("required", [])
    lines = []
    for field, field_schema in schema.get("properties", {}).items():
        line = f"- `{field}`: {_type_name(field_schema)}"
        if field not in required:
            line += ", необов'язкове"
        if "description" in field_schema:
            line += f" — {field_schema['description']}"
        lines.append(line)
    return lines


def _body_type(body: dict) -> str:
    schema = body.get("content", {}).get("application/json", {}).get("schema")
    return _type_name(schema) if schema else EMPTY


def _type_name(schema: dict) -> str:
    if "$ref" in schema:
        return _display_name(schema["$ref"].rsplit("/", 1)[-1])
    if "anyOf" in schema:
        # dict.fromkeys removes repeated names and keeps their order.
        return " / ".join(dict.fromkeys(_type_name(option) for option in schema["anyOf"]))
    if schema.get("type") == "array":
        return _type_name(schema["items"]) + "[]"
    return schema.get("type", "object")


def _display_name(schema_name: str) -> str:
    """Turn the generated name Page_UserOut_ into Page[UserOut]."""
    if schema_name.startswith("Page_"):
        return f"Page[{schema_name.removeprefix('Page_').removesuffix('_')}]"
    return schema_name


if __name__ == "__main__":
    main()
