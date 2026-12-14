import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CONCRETE_PAGE_TYPES = frozenset({"blog", "space", "resume", "bottle"})
CONCRETE_BUILTIN_EXTENSIONS = frozenset(
    {
        "mascot",
        "post_cover",
        "post_background",
        "space_banner",
        "space_background",
        "space_layout",
        "resume_style",
    }
)
FORBIDDEN_BRAND_LITERALS = frozenset({"dafeiyu"})
FORBIDDEN_CORE_LITERALS = CONCRETE_PAGE_TYPES | CONCRETE_BUILTIN_EXTENSIONS | FORBIDDEN_BRAND_LITERALS

GENERIC_CORE_MODULES = (
    "app/surface.py",
    "app/plugins/base.py",
    "app/extensions/base.py",
    "app/extensions/inheritance.py",
    "app/extensions/registry.py",
    "app/extensions/pack_schema.py",
    "app/extensions/pack_extension.py",
    "app/extensions/pack_validator.py",
    "app/extensions/pack_lifecycle.py",
    "app/extensions/packs.py",
    "app/project_service.py",
)

NO_PAGE_OR_BRAND_MODULES = (
    "app/extensions/mascot.py",
    "app/extensions/mascot_chat.py",
)


def _scan_module_ast(rel_path: str, forbidden: frozenset[str]) -> list[str]:
    source = (ROOT / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value.strip().lower()
            if val in forbidden or any(brand in val for brand in FORBIDDEN_BRAND_LITERALS):
                violations.append(f"{rel_path}:{node.lineno}: string literal {node.value!r}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            parts = set(node.module.split("."))
            bad = sorted(parts & forbidden)
            if bad:
                violations.append(f"{rel_path}:{node.lineno}: import from {node.module} ({bad})")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = set(alias.name.split("."))
                bad = sorted(parts & forbidden)
                if bad:
                    violations.append(f"{rel_path}:{node.lineno}: import {alias.name} ({bad})")
    return violations


def test_generic_core_has_zero_concrete_page_plugin_or_brand_names() -> None:
    violations: list[str] = []
    for rel_path in GENERIC_CORE_MODULES:
        violations.extend(_scan_module_ast(rel_path, FORBIDDEN_CORE_LITERALS))
    assert violations == [], "Core boundary violation:\n" + "\n".join(violations)


def test_mascot_modules_have_zero_page_types_or_brand_literals() -> None:
    forbidden = CONCRETE_PAGE_TYPES | FORBIDDEN_BRAND_LITERALS
    violations: list[str] = []
    for rel_path in NO_PAGE_OR_BRAND_MODULES:
        violations.extend(_scan_module_ast(rel_path, forbidden))
    assert violations == [], "Mascot boundary violation:\n" + "\n".join(violations)


def test_legacy_blog_extensions_package_retired() -> None:
    assert not (ROOT / "app" / "plugins" / "blog" / "extensions").exists()


def test_corner_offset_css_contract_present() -> None:
    app_css = (ROOT / "app" / "static" / "css" / "app.css").read_text(encoding="utf-8")
    for token in (
        "--sf-corner-br-offset: 0px;",
        "--sf-corner-bl-offset: 0px;",
        "--sf-corner-tr-offset: 0px;",
        "--sf-corner-tl-offset: 0px;",
    ):
        assert token in app_css
    mascot_css = (ROOT / "app" / "static" / "css" / "blog_ext_mascot.css").read_text(encoding="utf-8")
    assert "--sf-corner-br-offset:" in mascot_css
    assert "--sf-corner-bl-offset:" in mascot_css


def test_tracked_files_contain_no_local_host_paths() -> None:
    proc = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    host_path_re = re.compile(
        "(?:"
        + "/"
        + "home"
        + "/[A-Za-z0-9_.-]+|"
        + "/"
        + "Users"
        + "/[A-Za-z0-9_.-]+|"
        + r"C:\\"
        + "Users"
        + r"\\)"
    )
    hits: list[str] = []
    for raw_rel in proc.stdout.split(b"\x00"):
        if not raw_rel:
            continue
        rel = raw_rel.decode("utf-8")
        path = ROOT / rel
        if not path.is_file() or path.is_symlink():
            continue
        raw = path.read_bytes()
        if b"\x00" in raw:
            continue
        text = raw.decode("utf-8", errors="ignore")
        for lineno, line in enumerate(text.splitlines(), 1):
            if host_path_re.search(line):
                hits.append(f"{rel}:{lineno}")
    assert hits == [], "Tracked files leak host-local paths:\n" + "\n".join(hits)
