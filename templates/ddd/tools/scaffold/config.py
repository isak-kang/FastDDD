"""`scaffold config`: a settings component wired into Settings, .env.example and docs/environment.md."""

import re

from tools.scaffold import edits
from tools.scaffold.codegen import render
from tools.scaffold.errors import ScaffoldError
from tools.scaffold.names import check_config_name, config_variables
from tools.scaffold.plan import Plan

SETTINGS_PATH = "app/config/settings.py"
FIELDS_MARKER = "# fastddd:settings-fields"
INIT_MARKER = "# fastddd:settings-init"
ENV_EXAMPLE = ".env.example"
ENV_DOC = "docs/environment.md"

_TABLE_SEPARATOR = re.compile(r"\|(?:\s*:?-+:?\s*\|)+")


def plan_config(plan: Plan, name: str) -> str:
    """Add the component to ``plan``; return the path of the new component file."""
    check_config_name(name)
    variables = config_variables(name)
    config_class = f"{variables['Name']}Config"
    component = f"app/config/components/{name}.py"
    if (plan.root / component).exists():
        raise ScaffoldError(f"config component {name!r} already exists: {component}")
    if not (plan.root / SETTINGS_PATH).is_file():
        raise ScaffoldError(f"{SETTINGS_PATH} not found")
    settings = plan.read(SETTINGS_PATH)
    if re.search(rf"^\s+{name}\s*:", settings, re.MULTILINE):
        raise ScaffoldError(f"{SETTINGS_PATH} already has a field named {name!r}")

    plan.create(component, render("config/component.py.tmpl", variables, component))
    settings, added_import = edits.add_import(settings, f"app.config.components.{name}", config_class, SETTINGS_PATH)
    settings, added_field = edits.add_above_marker(settings, FIELDS_MARKER, f"{name}: {config_class}", SETTINGS_PATH)
    settings, added_init = edits.add_above_marker(settings, INIT_MARKER, f"{name}={config_class}(),", SETTINGS_PATH)
    plan.update(SETTINGS_PATH, settings, added_import + added_field + added_init)

    env = f"{variables['NAME']}_URL"
    _add_env_example(plan, name, env)
    _add_env_doc(plan, env, f"{config_class}.{name}_url")
    return component


def _add_env_example(plan: Plan, name: str, env: str) -> None:
    if not (plan.root / ENV_EXAMPLE).is_file():
        plan.skipped.append(f"{ENV_EXAMPLE} not found; add {env}= to it yourself")
        return
    text = plan.read(ENV_EXAMPLE)
    if re.search(rf"^{env}=", text, re.MULTILINE):
        plan.skipped.append(f"{ENV_EXAMPLE} already has {env}")
        return
    block = [f"# {name}: app/config/components/{name}.py (설명은 {ENV_DOC})", f"{env}="]
    head = text.rstrip("\n") + "\n\n" if text.strip() else ""
    plan.update(ENV_EXAMPLE, head + "\n".join(block) + "\n", block)


def _add_env_doc(plan: Plan, env: str, field: str) -> None:
    if not (plan.root / ENV_DOC).is_file():
        plan.skipped.append(f"{ENV_DOC} not found; document {env} yourself")
        return
    text = plan.read(ENV_DOC)
    if f"`{env}`" in text:
        plan.skipped.append(f"{ENV_DOC} already documents {env}")
        return
    row = f"| `{env}` | (비어 있음) | `{field}`. 예시로 만든 항목이므로 실제 용도에 맞게 이름과 설명을 고친다 |"
    plan.update(ENV_DOC, _add_table_row(text, row), [row])


def _add_table_row(text: str, row: str) -> str:
    """Append ``row`` to the first Markdown table, or add a table at the end when there is none."""
    lines = text.split("\n")
    for index in range(len(lines) - 1):
        if lines[index].startswith("|") and _TABLE_SEPARATOR.fullmatch(lines[index + 1].strip()):
            end = index + 2
            while end < len(lines) and lines[end].startswith("|"):
                end += 1
            lines.insert(end, row)
            return "\n".join(lines)
    table = ["| 변수 | 기본값 | 설명 |", "|------|--------|------|", row]
    return text.rstrip("\n") + "\n\n" + "\n".join(table) + "\n"
