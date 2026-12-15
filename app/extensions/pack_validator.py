import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from app.extensions.base import EXT_ID_RE
from app.extensions.pack_schema import (
    ALLOWED_ASSET_EXTS,
    ALLOWED_SLOTS,
    ICON_RE,
    MAX_ASSET_FILE_BYTES,
    MAX_ASSETS_PER_KIND,
    MAX_PACK_ARCHIVE_BYTES,
    MAX_PACK_EXTRACT_BYTES,
    MAX_PACK_ZIP_ENTRIES,
    MAX_PLUGINS_PER_PACK,
    PLUGIN_PATH_RE,
    SEMVER_RE,
    PackError,
    export_pack_contract,
    normalize_asset_rel,
    parse_config_schema,
    parse_pack_icon_overrides,
    parse_pack_tokens,
    parse_plugin_targeting,
    read_json_file,
    require_str,
    validate_homepage,
    validate_mount,
    validate_pack_id,
)
from app.uploads import MAX_EXPANSION_RATIO, InvalidUpload, extract_zip_tree, sanitize_svg


def validate_plugin_dir(
    pack_id: str,
    pack_name: str,
    local_id: str,
    src_plugin_dir: Path,
    dst_plugin_dir: Path | None,
) -> tuple[dict[str, Any], int, int]:
    del pack_name
    manifest = read_json_file(src_plugin_dir / "plugin.json", f"plugins/{local_id}/plugin.json")
    schema_version = manifest.get("schema_version")
    if type(schema_version) is not int or schema_version != 1:
        raise PackError(f"插件 {local_id} 的 schema_version 必须为 1", 422)
    declared_id = require_str(manifest, "id", "id", min_len=2, max_len=32, required=True)
    if not EXT_ID_RE.match(declared_id) or declared_id != local_id:
        raise PackError(f"插件标识 {declared_id} 必须与目录名 {local_id} 一致", 422)
    name = require_str(manifest, "name", "name", min_len=1, max_len=80, required=True)
    name_en = require_str(manifest, "name_en", "name_en", max_len=80)
    description = require_str(manifest, "description", "description", max_len=300)
    description_en = require_str(manifest, "description_en", "description_en", max_len=300)
    version = require_str(manifest, "version", "version", min_len=1, max_len=40, required=True)
    if not SEMVER_RE.match(version):
        raise PackError(f"插件 {local_id} 的版本号格式不正确", 422)
    icon = require_str(manifest, "icon", "icon", max_len=32) or "puzzle"
    if not ICON_RE.match(icon):
        raise PackError(f"插件 {local_id} 的图标名称格式不正确", 422)

    targets, requires, excludes, pages = parse_plugin_targeting(manifest, local_id)

    raw_slot = manifest.get("slot")
    if raw_slot is None:
        slot = "body_end" if manifest.get("mount") is not None else "none"
    elif isinstance(raw_slot, str) and raw_slot in ALLOWED_SLOTS:
        slot = raw_slot
    else:
        raise PackError(f"插件 {local_id} 的挂载槽位不受支持", 422)

    mount = validate_mount(manifest.get("mount"), slot)
    normalized_schema, _, _, _ = parse_config_schema(manifest.get("config_schema"))
    normalized_tokens = parse_pack_tokens(manifest.get("tokens"), local_id)
    normalized_icon_overrides = parse_pack_icon_overrides(manifest.get("icon_overrides"), local_id)

    raw_assets = manifest.get("assets")
    if raw_assets is None:
        raw_assets = {}
    if not isinstance(raw_assets, dict):
        raise PackError(f"插件 {local_id} 的 assets 配置必须是对象", 422)
    css_rels: list[str] = []
    js_rels: list[str] = []
    for asset_kind, expected_ext, out_list in (("css", ".css", css_rels), ("js", ".js", js_rels)):
        items = raw_assets.get(asset_kind, [])
        if not isinstance(items, list) or len(items) > MAX_ASSETS_PER_KIND:
            raise PackError(f"插件 {local_id} 的 {asset_kind} 资源数量超过上限（{MAX_ASSETS_PER_KIND}）", 422)
        for entry in items:
            rel = normalize_asset_rel(entry, expected_ext)
            if rel not in out_list:
                out_list.append(rel)

    src_assets_dir = src_plugin_dir / "assets"
    dst_assets_dir = (dst_plugin_dir / "assets") if dst_plugin_dir is not None else None
    copied_assets: dict[str, str] = {}
    svg_count = 0
    if src_assets_dir.exists():
        if src_assets_dir.is_symlink() or not src_assets_dir.is_dir():
            raise PackError(f"插件 {local_id} 的 assets 目录无效", 422)
        src_assets_root = src_assets_dir.resolve()
        for candidate in sorted(src_assets_dir.rglob("*")):
            if candidate.is_symlink():
                raise PackError(f"插件 {local_id} 资源包含不允许的符号链接", 422)
            rel_path = candidate.relative_to(src_assets_dir)
            if any(part.startswith(".") for part in rel_path.parts):
                raise PackError(f"插件 {local_id} 资源包含隐藏文件", 422)
            if candidate.is_dir():
                continue
            if not candidate.resolve().is_relative_to(src_assets_root):
                raise PackError(f"插件 {local_id} 资源路径越界", 422)
            suffix = candidate.suffix.lower()
            if suffix not in ALLOWED_ASSET_EXTS:
                raise PackError(f"插件 {local_id} 包含不允许的资源文件类型：{suffix or candidate.name}", 422)
            raw_bytes = candidate.read_bytes()
            if len(raw_bytes) > MAX_ASSET_FILE_BYTES:
                raise PackError(f"插件 {local_id} 资源文件 {rel_path.as_posix()} 超过 256KB 限制", 422)
            if suffix == ".svg":
                svg_count += 1
                try:
                    raw_bytes = sanitize_svg(raw_bytes)
                except InvalidUpload as exc:
                    raise PackError(f"插件 {local_id} 的 SVG 资源未通过安全校验：{exc}", 422) from exc
            if dst_assets_dir is not None:
                dst_file = dst_assets_dir / rel_path
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                dst_file.write_bytes(raw_bytes)
            copied_assets[rel_path.as_posix()] = hashlib.sha256(raw_bytes).hexdigest()[:8]

    for rel in (*css_rels, *js_rels, *normalized_icon_overrides.values()):
        if rel not in copied_assets:
            raise PackError(f"插件 {local_id} 声明的资源文件不存在：assets/{rel}", 422)

    normalized_manifest: dict[str, Any] = {
        "schema_version": 1,
        "id": local_id,
        "name": name,
        "name_en": name_en,
        "description": description,
        "description_en": description_en,
        "version": version,
        "icon": icon,
        "targets": list(targets),
        "pages": list(pages),
        "slot": slot,
        "mount": mount,
        "assets": {"css": css_rels, "js": js_rels},
        "config_schema": normalized_schema,
    }
    if requires is not None:
        normalized_manifest["requires"] = sorted(requires)
    if excludes is not None:
        normalized_manifest["excludes"] = sorted(excludes)
    if normalized_tokens:
        normalized_manifest["tokens"] = normalized_tokens
    if normalized_icon_overrides:
        normalized_manifest["icon_overrides"] = normalized_icon_overrides

    if dst_plugin_dir is not None:
        dst_plugin_dir.mkdir(parents=True, exist_ok=True)
        (dst_plugin_dir / "plugin.json").write_text(
            json.dumps(normalized_manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    summary: dict[str, Any] = {
        "id": f"{pack_id}.{local_id}",
        "local_id": local_id,
        "name": name,
        "name_en": name_en,
        "description": description,
        "description_en": description_en,
        "version": version,
        "icon": icon,
        "targets": list(targets),
    }
    if requires is not None:
        summary["requires"] = sorted(requires)
    if excludes is not None:
        summary["excludes"] = sorted(excludes)
    return summary, len(copied_assets), svg_count


def find_pack_root(extract_dir: Path) -> Path:
    if (extract_dir / "siteflow-pack.json").is_file():
        return extract_dir
    top_entries = [
        entry
        for entry in extract_dir.iterdir()
        if not entry.name.startswith(".") and entry.name != "__MACOSX"
    ]
    if len(top_entries) == 1 and top_entries[0].is_dir():
        candidate = top_entries[0]
        if (candidate / "siteflow-pack.json").is_file():
            return candidate
    raise PackError("插件包根目录缺少 siteflow-pack.json", 422)


def validate_pack_root(
    pack_root: Path,
    clean_dir: Path | None = None,
) -> tuple[dict[str, Any], int, int]:
    manifest = read_json_file(pack_root / "siteflow-pack.json", "siteflow-pack.json")
    schema_version = manifest.get("schema_version")
    if type(schema_version) is not int or schema_version != 1:
        raise PackError("siteflow-pack.json 的 schema_version 必须为 1", 422)

    pack_id = validate_pack_id(require_str(manifest, "id", "id", min_len=2, max_len=32, required=True))
    name = require_str(manifest, "name", "name", min_len=1, max_len=80, required=True)
    name_en = require_str(manifest, "name_en", "name_en", max_len=80)
    description = require_str(manifest, "description", "description", max_len=300)
    description_en = require_str(manifest, "description_en", "description_en", max_len=300)
    version = require_str(manifest, "version", "version", min_len=1, max_len=40, required=True)
    if not SEMVER_RE.match(version):
        raise PackError("插件包版本号格式不正确", 422)
    author = require_str(manifest, "author", "author", max_len=80)
    homepage = validate_homepage(manifest.get("homepage"))

    raw_plugins = manifest.get("plugins")
    if not isinstance(raw_plugins, list) or not (1 <= len(raw_plugins) <= MAX_PLUGINS_PER_PACK):
        raise PackError(f"插件包必须包含 1~{MAX_PLUGINS_PER_PACK} 个插件声明", 422)

    seen_plugins: set[str] = set()
    plugin_summaries: list[dict[str, Any]] = []
    plugin_paths: list[str] = []
    total_assets = 0
    total_svgs = 0
    pack_root_resolved = pack_root.resolve()
    for rel in raw_plugins:
        if not isinstance(rel, str):
            raise PackError("plugins 列表项必须是字符串路径", 422)
        cleaned_rel = rel.strip().replace("\\", "/")
        match = PLUGIN_PATH_RE.match(cleaned_rel)
        if not match:
            raise PackError(f"非法的插件目录路径：{rel}", 422)
        local_id = match.group(1)
        if local_id in seen_plugins:
            raise PackError(f"插件包内包含重复插件：{local_id}", 422)
        seen_plugins.add(local_id)
        src_plugin_dir = (pack_root / "plugins" / local_id).resolve()
        if not src_plugin_dir.is_relative_to(pack_root_resolved) or not src_plugin_dir.is_dir():
            raise PackError(f"插件目录不存在：{cleaned_rel}", 422)
        dst_plugin_dir = (clean_dir / "plugins" / local_id) if clean_dir is not None else None
        summary, asset_cnt, svg_cnt = validate_plugin_dir(
            pack_id, name, local_id, src_plugin_dir, dst_plugin_dir
        )
        plugin_summaries.append(summary)
        plugin_paths.append(cleaned_rel)
        total_assets += asset_cnt
        total_svgs += svg_cnt

    if clean_dir is not None:
        clean_dir.mkdir(parents=True, exist_ok=True)
        normalized_pack = {
            "schema_version": 1,
            "id": pack_id,
            "name": name,
            "name_en": name_en,
            "description": description,
            "description_en": description_en,
            "version": version,
            "author": author,
            "homepage": homepage,
            "plugins": plugin_paths,
        }
        (clean_dir / "siteflow-pack.json").write_text(
            json.dumps(normalized_pack, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    meta = {
        "id": pack_id,
        "name": name,
        "name_en": name_en,
        "description": description,
        "description_en": description_en,
        "version": version,
        "author": author,
        "homepage": homepage,
        "plugin_count": len(plugin_summaries),
        "plugins": plugin_summaries,
    }
    return meta, total_assets, total_svgs


def stage_and_validate_pack(archive: bytes, tmp_root: Path) -> tuple[dict[str, Any], Path]:
    extract_dir = tmp_root / "extract"
    clean_dir = tmp_root / "clean"
    try:
        extract_zip_tree(
            archive,
            extract_dir,
            max_entries=MAX_PACK_ZIP_ENTRIES,
            max_extract_bytes=MAX_PACK_EXTRACT_BYTES,
            max_ratio=MAX_EXPANSION_RATIO,
        )
    except InvalidUpload as exc:
        raise PackError(str(exc), 422) from exc

    pack_root = find_pack_root(extract_dir)
    meta, _, _ = validate_pack_root(pack_root, clean_dir=clean_dir)
    return meta, clean_dir


def _collect_repo_files(root: Path) -> list[Path]:
    root_resolved = root.resolve()
    files: list[Path] = []
    for candidate in sorted(root.rglob("*")):
        rel = candidate.relative_to(root)
        if ".git" in rel.parts:
            continue
        if candidate.is_symlink():
            raise PackError(f"插件包不允许包含符号链接：{rel.as_posix()}", 422)
        if not candidate.resolve().is_relative_to(root_resolved):
            raise PackError(f"文件路径越界：{rel.as_posix()}", 422)
        if candidate.is_file():
            files.append(candidate)
    return files


def _check_plugin_js_syntax(root: Path) -> int:
    js_files = sorted((root / "plugins").glob("*/assets/*.js"))
    if not js_files:
        return 0
    node_bin = shutil.which("node")
    if node_bin is None:
        raise PackError("未找到 node 可执行文件，无法执行 JS 语法校验", 422)
    for js_file in js_files:
        proc = subprocess.run(
            [node_bin, "--check", str(js_file)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            rel = js_file.relative_to(root).as_posix()
            detail = (proc.stderr or proc.stdout).strip()
            raise PackError(f"{rel} 语法校验失败：{detail}", 422)
    return len(js_files)


def validate_pack_directory(
    root: Path,
    *,
    check_js: bool = True,
    check_zip: bool = True,
) -> dict[str, Any]:
    root_path = root.resolve()
    files = _collect_repo_files(root_path)
    meta, asset_count, svg_count = validate_pack_root(root_path, clean_dir=None)

    plugins_root = root_path / "plugins"
    if plugins_root.is_dir():
        declared_ids = {p["local_id"] for p in meta["plugins"]}
        disk_ids = {
            entry.name
            for entry in plugins_root.iterdir()
            if entry.is_dir() and not entry.name.startswith(".")
        }
        undeclared = sorted(disk_ids - declared_ids)
        if undeclared:
            raise PackError(f"siteflow-pack.json 未声明插件目录：{', '.join(undeclared)}", 422)

    js_count = _check_plugin_js_syntax(root_path) if check_js else 0

    zip_bytes_len = 0
    if check_zip:
        buf = io.BytesIO()
        prefix = f"{meta['id']}-main/"
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in files:
                rel = file_path.relative_to(root_path).as_posix()
                zf.writestr(f"{prefix}{rel}", file_path.read_bytes())
        archive_bytes = buf.getvalue()
        zip_bytes_len = len(archive_bytes)
        if zip_bytes_len > MAX_PACK_ARCHIVE_BYTES:
            raise PackError(f"ZIP 体积 {zip_bytes_len} 超过上限 {MAX_PACK_ARCHIVE_BYTES}", 413)
        with tempfile.TemporaryDirectory(prefix="sf-pack-check-") as tmp_dir:
            stage_and_validate_pack(archive_bytes, Path(tmp_dir))

    return {
        "ok": True,
        "pack_id": meta["id"],
        "version": meta["version"],
        "plugins": meta["plugin_count"],
        "assets": asset_count,
        "js": js_count,
        "svgs": svg_count,
        "zip_bytes": zip_bytes_len,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.extensions.pack_validator",
        description="Validate a SiteFlow declarative plugin pack or export the single-source pack contract.",
    )
    parser.add_argument("pack_dir", nargs="?", default=".", help="Path to plugin pack root directory")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON on stdout")
    parser.add_argument("--no-js", action="store_true", help="Skip node --check on plugin JS assets")
    parser.add_argument("--no-zip", action="store_true", help="Skip ZIP packaging round-trip smoke test")
    parser.add_argument(
        "--export-contract",
        nargs="?",
        const="-",
        default=None,
        metavar="PATH",
        help="Export the single-source pack contract JSON to stdout ('-') or PATH",
    )
    args = parser.parse_args(argv)

    if args.export_contract is not None:
        rendered = json.dumps(export_pack_contract(), ensure_ascii=False, indent=2) + "\n"
        if args.export_contract == "-":
            sys.stdout.write(rendered)
        else:
            out_path = Path(args.export_contract)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(rendered, encoding="utf-8")
        return 0

    try:
        report = validate_pack_directory(
            Path(args.pack_dir),
            check_js=not args.no_js,
            check_zip=not args.no_zip,
        )
    except PackError as exc:
        if args.as_json:
            print(json.dumps({"ok": False, "error": exc.message}, ensure_ascii=False))
        else:
            print(f"ERROR: {exc.message}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(
            f"validate_pack: OK (plugins={report['plugins']}, assets={report['assets']}, "
            f"js={report['js']}, svgs={report['svgs']}, zip={report['zip_bytes']} bytes)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
