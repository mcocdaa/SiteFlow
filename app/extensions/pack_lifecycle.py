import json
import os
import re
import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Config
from app.extensions.base import (
    OFFICIAL_PACK_ID,
    OFFICIAL_PACK_NAME,
    PACK_ID_RE,
    is_project_media_url,
)
from app.extensions.pack_extension import (
    invalidate_pack_cache,
    packs_index_path,
    packs_store_dir,
    plugins_dir,
    read_index,
)
from app.extensions.pack_schema import (
    CONTROL_RE,
    MAX_PACK_ARCHIVE_BYTES,
    MAX_PACKS,
    PackError,
    allowed_targets,
)
from app.extensions.pack_validator import stage_and_validate_pack
from app.models import Project
from app.og import fetch_archive, validate_public_host
from app.uploads import delete_project_media_url, remove_tree

_GH_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_GH_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,120}$")


def write_index(data_dir: Path, packs: list[dict[str, Any]]) -> None:
    folder = plugins_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    index_path = packs_index_path(data_dir)
    tmp_path = folder / f"packs.{secrets.token_hex(6)}.tmp"
    payload = {"schema_version": 1, "packs": packs}
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, index_path)


def swap_pack_dir(config: Config, pack_id: str, staged_dir: Path) -> None:
    packs_root = packs_store_dir(config.data)
    packs_root.mkdir(parents=True, exist_ok=True)
    dest_dir = packs_root / pack_id
    backup_dir = config.data / "tmp" / f"pack_backup_{secrets.token_hex(6)}"
    backup_dir.parent.mkdir(parents=True, exist_ok=True)
    if dest_dir.exists():
        remove_tree(backup_dir)
        dest_dir.rename(backup_dir)
    try:
        staged_dir.rename(dest_dir)
    except Exception:
        if backup_dir.exists() and not dest_dir.exists():
            backup_dir.rename(dest_dir)
        raise
    finally:
        remove_tree(backup_dir)


def resolve_pack_urls(raw_url: str) -> tuple[str, list[str]]:
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise PackError("插件包地址不能为空", 400)
    if CONTROL_RE.search(raw_url):
        raise PackError("插件包地址包含非法字符", 400)
    cleaned = raw_url.strip()
    if len(cleaned) > 500:
        raise PackError("插件包地址过长", 400)
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise PackError("插件包订阅地址仅支持 HTTPS", 400)
    if parsed.username is not None or parsed.password is not None:
        raise PackError("插件包地址不允许包含认证信息", 400)
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise PackError("插件包地址缺少有效主机名", 400)
    parts = [seg for seg in parsed.path.split("/") if seg]
    if host == "github.com":
        if len(parts) == 2:
            owner = parts[0]
            repo = parts[1].removesuffix(".git")
            if (
                not _GH_SEGMENT_RE.match(owner)
                or not _GH_SEGMENT_RE.match(repo)
                or owner in (".", "..")
                or repo in (".", "..")
            ):
                raise PackError("无效的 GitHub 仓库地址", 400)
            canonical = f"https://github.com/{owner}/{repo}"
            return canonical, [
                f"https://github.com/{owner}/{repo}/archive/refs/heads/main.zip",
                f"https://github.com/{owner}/{repo}/archive/refs/heads/master.zip",
            ]
        if len(parts) >= 4 and parts[2] == "tree":
            owner = parts[0]
            repo = parts[1].removesuffix(".git")
            ref = "/".join(parts[3:])
            if (
                not _GH_SEGMENT_RE.match(owner)
                or not _GH_SEGMENT_RE.match(repo)
                or not _GH_REF_RE.match(ref)
                or ".." in ref.split("/")
            ):
                raise PackError("无效的 GitHub 分支或标签地址", 400)
            canonical = f"https://github.com/{owner}/{repo}/tree/{ref}"
            return canonical, [
                f"https://github.com/{owner}/{repo}/archive/refs/heads/{ref}.zip",
                f"https://github.com/{owner}/{repo}/archive/refs/tags/{ref}.zip",
            ]
        if parsed.path.lower().endswith(".zip"):
            return cleaned, [cleaned]
        raise PackError("不支持的 GitHub 地址格式，请填写仓库主页、/tree/分支 或 .zip 链接", 400)
    if parsed.path.lower().endswith(".zip"):
        return cleaned, [cleaned]
    raise PackError("仅支持 GitHub 仓库地址或 .zip 插件包直链", 400)


def download_pack_archive(
    raw_url: str,
    *,
    validate_host_fn: Callable[[str], Any] = validate_public_host,
    fetch_archive_fn: Callable[..., bytes] = fetch_archive,
) -> tuple[str, bytes]:
    canonical_url, candidates = resolve_pack_urls(raw_url)
    try:
        validate_host_fn(candidates[0])
    except ValueError as exc:
        raise PackError(str(exc), 400) from exc

    last_error = "无法下载插件包"
    for idx, candidate in enumerate(candidates):
        try:
            archive = fetch_archive_fn(candidate, max_bytes=MAX_PACK_ARCHIVE_BYTES, timeout=15.0)
            return canonical_url, archive
        except ValueError as exc:
            last_error = str(exc)
            if "HTTP 404" in last_error and idx + 1 < len(candidates):
                continue
            status = 413 if "超过大小限制" in last_error else 400
            raise PackError(last_error, status) from exc
    raise PackError(last_error, 400)


def list_packs(config: Config) -> list[dict[str, Any]]:
    from app.extensions.registry import _resolved_targets, builtin_extensions

    builtins = builtin_extensions()
    official_entry: dict[str, Any] = {
        "id": OFFICIAL_PACK_ID,
        "name": OFFICIAL_PACK_NAME,
        "name_en": "SiteFlow Official Plugins",
        "description": "SiteFlow 内置官方扩展插件集，按能力位适配各类应用页面。",
        "description_en": "Built-in official SiteFlow extensions matched by page capabilities.",
        "version": "2.0.0",
        "author": "SiteFlow",
        "homepage": "",
        "builtin": True,
        "source_type": "builtin",
        "source_url": "",
        "installed_at": "",
        "updated_at": "",
        "plugin_count": len(builtins),
        "plugins": [
            {
                "id": ext.id,
                "local_id": ext.id,
                "name": ext.name,
                "name_key": ext.name_key,
                "description": ext.description,
                "description_key": ext.description_key,
                "version": ext.version,
                "icon": ext.icon,
                "targets": _resolved_targets(ext),
            }
            for ext in builtins
        ],
    }
    out = [official_entry]
    for entry in read_index(config.data):
        item = dict(entry)
        item["builtin"] = False
        out.append(item)
    return out


def install_pack_from_url(
    config: Config,
    url: str,
    *,
    validate_host_fn: Callable[[str], Any] = validate_public_host,
    fetch_archive_fn: Callable[..., bytes] = fetch_archive,
) -> dict[str, Any]:
    canonical_url, archive = download_pack_archive(
        url,
        validate_host_fn=validate_host_fn,
        fetch_archive_fn=fetch_archive_fn,
    )
    tmp_root = config.data / "tmp" / f"pack_url_{secrets.token_hex(8)}"
    tmp_root.mkdir(parents=True, exist_ok=True)
    try:
        meta, staged_dir = stage_and_validate_pack(archive, tmp_root)
        pack_id = meta["id"]
        existing = read_index(config.data)
        if any(item.get("id") == pack_id for item in existing):
            raise PackError(f"插件包 {pack_id} 已订阅，请使用同步功能更新", 409)
        if len(existing) >= MAX_PACKS:
            raise PackError(f"已达到插件包订阅数量上限（{MAX_PACKS}）", 400)
        now = datetime.now(UTC).isoformat()
        record = {
            **meta,
            "builtin": False,
            "source_type": "url",
            "source_url": canonical_url,
            "installed_at": now,
            "updated_at": now,
        }
        swap_pack_dir(config, pack_id, staged_dir)
        existing.append(record)
        write_index(config.data, existing)
        invalidate_pack_cache(config.data)
        return record
    finally:
        remove_tree(tmp_root)


def install_pack_from_zip(config: Config, raw: bytes, *, replace: bool = True) -> dict[str, Any]:
    if not raw:
        raise PackError("上传的插件包文件不能为空", 422)
    if len(raw) > MAX_PACK_ARCHIVE_BYTES:
        raise PackError("插件包文件不能超过 10MB", 413)
    tmp_root = config.data / "tmp" / f"pack_zip_{secrets.token_hex(8)}"
    tmp_root.mkdir(parents=True, exist_ok=True)
    try:
        meta, staged_dir = stage_and_validate_pack(raw, tmp_root)
        pack_id = meta["id"]
        existing = read_index(config.data)
        match_idx = next((i for i, item in enumerate(existing) if item.get("id") == pack_id), None)
        if match_idx is not None and not replace:
            raise PackError(f"插件包 {pack_id} 已存在", 409)
        if match_idx is None and len(existing) >= MAX_PACKS:
            raise PackError(f"已达到插件包订阅数量上限（{MAX_PACKS}）", 400)
        now = datetime.now(UTC).isoformat()
        installed_at = str(existing[match_idx].get("installed_at", now)) if match_idx is not None else now
        record = {
            **meta,
            "builtin": False,
            "source_type": "upload",
            "source_url": "",
            "installed_at": installed_at,
            "updated_at": now,
        }
        swap_pack_dir(config, pack_id, staged_dir)
        if match_idx is not None:
            existing[match_idx] = record
        else:
            existing.append(record)
        write_index(config.data, existing)
        invalidate_pack_cache(config.data)
        return record
    finally:
        remove_tree(tmp_root)


def sync_pack(
    config: Config,
    pack_id: str,
    *,
    validate_host_fn: Callable[[str], Any] = validate_public_host,
    fetch_archive_fn: Callable[..., bytes] = fetch_archive,
) -> dict[str, Any]:
    if pack_id == OFFICIAL_PACK_ID:
        raise PackError("官方内置插件包无需远程同步", 400)
    if not PACK_ID_RE.match(pack_id):
        raise PackError("无效的插件包标识", 400)
    existing = read_index(config.data)
    match_idx = next((i for i, item in enumerate(existing) if item.get("id") == pack_id), None)
    if match_idx is None:
        raise PackError("插件包不存在", 404)
    current = existing[match_idx]
    source_url = str(current.get("source_url", ""))
    if current.get("source_type") != "url" or not source_url:
        raise PackError("本地上传的插件包不支持远程同步，请重新上传 ZIP", 400)

    canonical_url, archive = download_pack_archive(
        source_url,
        validate_host_fn=validate_host_fn,
        fetch_archive_fn=fetch_archive_fn,
    )
    tmp_root = config.data / "tmp" / f"pack_sync_{secrets.token_hex(8)}"
    tmp_root.mkdir(parents=True, exist_ok=True)
    try:
        meta, staged_dir = stage_and_validate_pack(archive, tmp_root)
        if meta["id"] != pack_id:
            raise PackError("远程插件包标识与当前订阅不一致", 422)
        now = datetime.now(UTC).isoformat()
        record = {
            **meta,
            "builtin": False,
            "source_type": "url",
            "source_url": canonical_url,
            "installed_at": str(current.get("installed_at", now)),
            "updated_at": now,
        }
        swap_pack_dir(config, pack_id, staged_dir)
        existing[match_idx] = record
        write_index(config.data, existing)
        invalidate_pack_cache(config.data)
        return record
    finally:
        remove_tree(tmp_root)


def _extract_local_media_strings(value: object, out: set[str]) -> None:
    if isinstance(value, str):
        if is_project_media_url(value):
            out.add(value)
    elif isinstance(value, dict):
        for item in value.values():
            _extract_local_media_strings(item, out)
    elif isinstance(value, list):
        for item in value:
            _extract_local_media_strings(item, out)


def delete_pack(config: Config, pack_id: str, db: Session) -> dict[str, Any]:
    if pack_id == OFFICIAL_PACK_ID:
        raise PackError("不能取消订阅官方内置插件包", 400)
    if not PACK_ID_RE.match(pack_id):
        raise PackError("无效的插件包标识", 400)
    existing = read_index(config.data)
    remaining = [item for item in existing if item.get("id") != pack_id]
    if len(remaining) == len(existing):
        raise PackError("插件包不存在", 404)

    prefix = f"{pack_id}."
    cleaned_projects = 0
    stale_media: list[tuple[str, set[str], set[str]]] = []
    projects = list(db.execute(select(Project).where(Project.type.in_(allowed_targets()))).scalars())
    now = datetime.now(UTC).isoformat()
    for project in projects:
        try:
            parsed = json.loads(project.content or "{}")
        except json.JSONDecodeError:
            continue
        if not isinstance(parsed, dict):
            continue
        ext_map = parsed.get("extensions")
        if not isinstance(ext_map, dict):
            continue
        removed_keys = [
            key for key in list(ext_map.keys()) if isinstance(key, str) and key.startswith(prefix)
        ]
        if not removed_keys:
            continue
        removed_urls: set[str] = set()
        for key in removed_keys:
            _extract_local_media_strings(ext_map.pop(key, None), removed_urls)
        if not ext_map:
            parsed.pop("extensions", None)
        remaining_urls: set[str] = set()
        if removed_urls:
            _extract_local_media_strings(parsed, remaining_urls)
            stale_media.append((project.slug, removed_urls, remaining_urls))
        project.content = json.dumps(parsed, ensure_ascii=False)
        project.updated_at = now
        cleaned_projects += 1

    site_cleaned = False
    from app.extensions.inheritance import load_site_extensions, save_site_extensions

    site_map = load_site_extensions(db)
    site_removed = [key for key in list(site_map.keys()) if key.startswith(prefix)]
    if site_removed:
        for key in site_removed:
            site_map.pop(key, None)
        save_site_extensions(db, site_map)
        site_cleaned = True

    if cleaned_projects or site_cleaned:
        db.commit()
    for slug, removed_urls, remaining_urls in stale_media:
        for url in removed_urls - remaining_urls:
            delete_project_media_url(config, slug, url)

    remove_tree(packs_store_dir(config.data) / pack_id)
    write_index(config.data, remaining)
    invalidate_pack_cache(config.data)
    return {"pack_id": pack_id, "cleaned_projects": cleaned_projects}
