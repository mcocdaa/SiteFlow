import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

from markupsafe import Markup

from app.config import Config
from app.extensions.base import (
    ALLOWED_OVERRIDE_ICONS,
    EXT_ID_RE,
    OFFICIAL_PACK_ID,
    PACK_ID_RE,
    STRUCTURED_SLOTS,
    BaseExtension,
    ConfigField,
    PageKind,
    SlotKind,
    StructuredSlotKind,
    TargetType,
    infer_capabilities_from_targets,
    sanitize_bool,
    sanitize_choice,
    sanitize_float,
    sanitize_int,
    sanitize_text,
    sanitize_theme_tokens,
)
from app.extensions.pack_schema import (
    ALLOWED_ASSET_EXTS,
    ALLOWED_MOUNT_TAGS,
    ALLOWED_SLOTS,
    PackError,
    allowed_pages,
    allowed_targets,
    default_pages_for_targets,
    normalize_asset_rel,
    parse_capabilities_field,
    parse_config_schema,
)
from app.models import Project
from app.plugins.base import InvalidContent
from app.surface import Capability

_PACK_CACHE: dict[Path, tuple[tuple[int, int] | None, list["PackExtension"]]] = {}


class PackExtension(BaseExtension):
    def __init__(
        self,
        *,
        pack_id: str,
        pack_name: str,
        local_id: str,
        name: str,
        name_en: str,
        description: str,
        description_en: str,
        version: str,
        icon: str,
        targets: tuple[TargetType, ...],
        pages: tuple[PageKind, ...],
        slot: str,
        mount: dict[str, str],
        static_css: tuple[str, ...],
        static_js: tuple[str, ...],
        config_schema: tuple[ConfigField, ...],
        defaults: dict[str, Any],
        int_fields: set[str],
        tokens: dict[str, str] | None = None,
        icon_overrides: dict[str, str] | None = None,
        requires: frozenset[Capability] | None = None,
        excludes: frozenset[Capability] | None = None,
    ) -> None:
        self.id = f"{pack_id}.{local_id}"
        self.pack_id = pack_id
        self.pack_name = pack_name
        self.local_id = local_id
        self.targets = targets
        if requires is None and excludes is None:
            inferred_req, inferred_exc = infer_capabilities_from_targets(targets)
            self.requires = inferred_req
            self.excludes = inferred_exc
        else:
            self.requires = requires if requires is not None else frozenset()
            self.excludes = excludes if excludes is not None else frozenset()
        self.pages = pages
        self.slot = slot
        self.mount = mount
        self.name = name
        self.name_en = name_en
        self.name_key = ""
        self.description = description
        self.description_en = description_en
        self.description_key = ""
        self.version = version
        self.icon = icon
        self.media_kinds = ()
        self.static_css = static_css
        self.static_js = static_js
        self.asset_base = f"/media/plugins/{pack_id}/{local_id}/"
        self.config_schema = config_schema
        self._defaults = defaults
        self._int_fields = int_fields
        self._tokens = dict(tokens) if tokens else {}
        self._icon_overrides = dict(icon_overrides) if icon_overrides else {}
        self.body_start_template = "extensions/_declarative_widget.html" if slot == "body_start" else None
        self.main_start_template = "extensions/_declarative_widget.html" if slot == "main_start" else None
        self.body_end_template = "extensions/_declarative_widget.html" if slot == "body_end" else None

    @property
    def default_config(self) -> dict[str, Any]:
        return dict(self._defaults)

    @default_config.setter
    def default_config(self, value: dict[str, Any]) -> None:
        self._defaults = dict(value)

    def normalize_config(
        self,
        raw: object,
        *,
        strict: bool = False,
        project_slug: str | None = None,
    ) -> dict[str, Any]:
        if raw is None:
            return dict(self._defaults)
        if not isinstance(raw, dict):
            if strict:
                raise InvalidContent(f"插件 {self.name} 的配置必须是对象")
            return dict(self._defaults)
        out: dict[str, Any] = {}
        for field in self.config_schema:
            default_val = self._defaults.get(field.key)
            raw_val = raw.get(field.key)
            if field.kind == "boolean":
                out[field.key] = sanitize_bool(raw_val, bool(default_val), strict=strict)
            elif field.kind == "select":
                allowed = [opt.value for opt in field.options]
                out[field.key] = sanitize_choice(raw_val, allowed, str(default_val or ""), strict=strict)
            elif field.kind in ("text", "textarea"):
                if raw_val is None:
                    out[field.key] = str(default_val or "")
                elif not isinstance(raw_val, str):
                    if strict:
                        raise InvalidContent(f"配置项 {field.label_default} 必须是文本")
                    out[field.key] = str(default_val or "")
                else:
                    out[field.key] = sanitize_text(raw_val, field.max_length)
            elif field.kind == "number" and field.key in self._int_fields:
                low_i = int(field.min_value) if field.min_value is not None else -1_000_000
                high_i = int(field.max_value) if field.max_value is not None else 1_000_000
                out[field.key] = sanitize_int(
                    raw_val,
                    int(default_val) if isinstance(default_val, (int, float)) else low_i,
                    low=low_i,
                    high=high_i,
                    strict=strict,
                )
            elif field.kind in ("number", "range"):
                low_f = float(field.min_value) if field.min_value is not None else -1_000_000.0
                high_f = float(field.max_value) if field.max_value is not None else 1_000_000.0
                out[field.key] = sanitize_float(
                    raw_val,
                    float(default_val) if isinstance(default_val, (int, float)) else low_f,
                    low=low_f,
                    high=high_f,
                    step=field.step,
                    strict=strict,
                )
        return out

    def matches_page(self, page: PageKind) -> bool:
        if not self.pages or page in self.pages:
            return True
        if not self.requires and not self.excludes and self.targets:
            return set(default_pages_for_targets(self.targets)).issubset(self.pages)
        return False

    def render_page_context(
        self,
        *,
        page: PageKind,
        project: Project,
        content: dict[str, Any],
        config: dict[str, Any],
        posts: list[dict[str, Any]] | None = None,
        post: dict[str, Any] | None = None,
        is_admin: bool = False,
    ) -> dict[str, Any]:
        if not self.matches_page(page):
            return {"active": False}
        return {
            "active": True,
            "ext_id": self.id,
            "pack_id": self.pack_id,
            "local_id": self.local_id,
            "page": page,
            "project_slug": project.slug,
            "asset_base": self.asset_base,
            "mount_tag": self.mount.get("tag", "div"),
            "mount_class": self.mount.get("class", ""),
            "aria_label": self.mount.get("aria_label", ""),
            "config": config,
        }

    def theme_tokens(
        self,
        page: PageKind,
        config: dict[str, Any],
    ) -> dict[str, str]:
        if not self.matches_page(page) or not self._tokens:
            return {}
        return dict(self._tokens)

    def icon_overrides(
        self,
        page: PageKind,
        config: dict[str, Any],
    ) -> dict[str, str]:
        if not self.matches_page(page) or not self._icon_overrides:
            return {}
        return dict(self._icon_overrides)

    def inject_html(
        self,
        *,
        slot: SlotKind,
        page: PageKind,
        project: Project,
        content: dict[str, Any],
        config: dict[str, Any],
        context: dict[str, Any],
    ) -> Markup:
        if not context.get("active"):
            return Markup("")
        expected = {
            "start": "body_start",
            "main_start": "main_start",
            "end": "body_end",
        }.get(slot)
        if expected != self.slot:
            return Markup("")
        return self.render_fragment(
            "extensions/_declarative_widget.html",
            {
                "page": page,
                "project": project,
                "content": content,
                "config": config,
                "ext_ctx": context,
            },
        )

    def inject_slot(
        self,
        slot: StructuredSlotKind | SlotKind,
        page: PageKind,
        project: Project,
        content: dict[str, Any],
        config: dict[str, Any],
        context: dict[str, Any],
    ) -> Markup:
        if slot in ("start", "main_start", "end"):
            return self.inject_html(
                slot=slot,
                page=page,
                project=project,
                content=content,
                config=config,
                context=context,
            )
        if not context.get("active") or slot not in STRUCTURED_SLOTS or slot != self.slot:
            return Markup("")
        return self.render_fragment(
            "extensions/_declarative_widget.html",
            {
                "slot": slot,
                "page": page,
                "project": project,
                "content": content,
                "config": config,
                "ext_ctx": context,
            },
        )


def plugins_dir(data_dir: Path) -> Path:
    return data_dir / "plugins"


def packs_index_path(data_dir: Path) -> Path:
    return plugins_dir(data_dir) / "packs.json"


def packs_store_dir(data_dir: Path) -> Path:
    return plugins_dir(data_dir) / "packs"


def invalidate_pack_cache(data_dir: Path | None = None) -> None:
    if data_dir is None:
        _PACK_CACHE.clear()
        return
    _PACK_CACHE.pop(data_dir.resolve(), None)


def read_index(data_dir: Path) -> list[dict[str, Any]]:
    index_path = packs_index_path(data_dir)
    if not index_path.is_file():
        return []
    try:
        parsed = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(parsed, dict) or not isinstance(parsed.get("packs"), list):
        return []
    return [item for item in parsed["packs"] if isinstance(item, dict)]


def load_pack_extension_from_disk(
    pack_id: str,
    pack_name: str,
    local_id: str,
    plugin_dir: Path,
) -> PackExtension | None:
    manifest_path = plugin_dir / "plugin.json"
    if not manifest_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(manifest, dict):
        return None
    try:
        _, schema_fields, defaults, int_fields = parse_config_schema(manifest.get("config_schema"))
        requires = parse_capabilities_field(manifest.get("requires"), "requires", local_id)
        excludes = parse_capabilities_field(manifest.get("excludes"), "excludes", local_id)
    except PackError:
        return None

    if requires is not None and excludes is not None and not requires.isdisjoint(excludes):
        return None

    valid_targets = allowed_targets()
    targets_raw = manifest.get("targets")
    if isinstance(targets_raw, list):
        targets = tuple(t for t in targets_raw if isinstance(t, str) and t in valid_targets)
    else:
        targets = ()
    if not targets and requires is None and excludes is None:
        return None

    valid_pages = allowed_pages()
    pages_raw = manifest.get("pages")
    if isinstance(pages_raw, list) and pages_raw:
        pages = tuple(p for p in pages_raw if isinstance(p, str) and p in valid_pages)
    else:
        pages = default_pages_for_targets(targets) if targets else valid_pages

    slot = str(manifest.get("slot", "none"))
    if slot not in ALLOWED_SLOTS:
        slot = "none"
    mount_raw = manifest.get("mount")
    mount = mount_raw if isinstance(mount_raw, dict) else {}
    assets_raw = manifest.get("assets") if isinstance(manifest.get("assets"), dict) else {}
    assets_dir = plugin_dir / "assets"

    def _build_asset_urls(key: str) -> tuple[str, ...]:
        items = assets_raw.get(key) if isinstance(assets_raw, dict) else None
        if not isinstance(items, list):
            return ()
        urls: list[str] = []
        for rel in items:
            if not isinstance(rel, str):
                continue
            file_path = assets_dir / rel
            if not file_path.is_file():
                continue
            try:
                digest = hashlib.sha256(file_path.read_bytes()).hexdigest()[:8]
            except OSError:
                continue
            urls.append(f"/media/plugins/{pack_id}/{local_id}/{rel}?v={digest}")
        return tuple(urls)

    def _build_icon_override_urls() -> dict[str, str]:
        raw_map = manifest.get("icon_overrides")
        if not isinstance(raw_map, dict) or not assets_dir.is_dir():
            return {}
        assets_root = assets_dir.resolve()
        resolved: dict[str, str] = {}
        for icon_name, rel in raw_map.items():
            if not isinstance(icon_name, str) or icon_name not in ALLOWED_OVERRIDE_ICONS:
                continue
            if not isinstance(rel, str):
                continue
            try:
                norm_rel = normalize_asset_rel(rel, ".svg")
            except PackError:
                continue
            file_path = (assets_dir / norm_rel).resolve()
            if not file_path.is_relative_to(assets_root) or not file_path.is_file():
                continue
            try:
                digest = hashlib.sha256(file_path.read_bytes()).hexdigest()[:8]
            except OSError:
                continue
            resolved[icon_name] = f"/media/plugins/{pack_id}/{local_id}/{norm_rel}?v={digest}"
        return resolved

    return PackExtension(
        pack_id=pack_id,
        pack_name=pack_name,
        local_id=local_id,
        name=str(manifest.get("name", local_id)),
        name_en=str(manifest.get("name_en", "")),
        description=str(manifest.get("description", "")),
        description_en=str(manifest.get("description_en", "")),
        version=str(manifest.get("version", "1.0.0")),
        icon=str(manifest.get("icon", "puzzle")),
        targets=targets,
        pages=pages,
        slot=slot,
        mount={
            "tag": str(mount.get("tag", "div"))
            if str(mount.get("tag", "div")) in ALLOWED_MOUNT_TAGS
            else "div",
            "class": str(mount.get("class", "")),
            "aria_label": str(mount.get("aria_label", "")),
        },
        static_css=_build_asset_urls("css"),
        static_js=_build_asset_urls("js"),
        config_schema=schema_fields,
        defaults=defaults,
        int_fields=int_fields,
        tokens=sanitize_theme_tokens(manifest.get("tokens"), strict=False),
        icon_overrides=_build_icon_override_urls(),
        requires=requires,
        excludes=excludes,
    )


def load_pack_extensions(config: Config | None) -> list[PackExtension]:
    if config is None:
        return []
    data_root = config.data.resolve()
    index_path = packs_index_path(data_root)
    try:
        st = index_path.stat()
        stat_key: tuple[int, int] | None = (st.st_mtime_ns, st.st_size)
    except OSError:
        stat_key = None

    cached = _PACK_CACHE.get(data_root)
    if cached is not None and cached[0] == stat_key:
        return list(cached[1])

    if stat_key is None:
        _PACK_CACHE[data_root] = (None, [])
        return []

    packs = read_index(data_root)
    loaded: list[PackExtension] = []
    packs_dir = packs_store_dir(data_root)
    for pack_entry in packs:
        pack_id = str(pack_entry.get("id", ""))
        pack_name = str(pack_entry.get("name", pack_id))
        if not PACK_ID_RE.match(pack_id) or pack_id == OFFICIAL_PACK_ID:
            continue
        pack_dir = packs_dir / pack_id
        plugins_meta = pack_entry.get("plugins")
        if not isinstance(plugins_meta, list):
            continue
        for pmeta in plugins_meta:
            if not isinstance(pmeta, dict):
                continue
            local_id = str(pmeta.get("local_id", ""))
            if not EXT_ID_RE.match(local_id):
                continue
            ext = load_pack_extension_from_disk(pack_id, pack_name, local_id, pack_dir / "plugins" / local_id)
            if ext is not None:
                loaded.append(ext)

    _PACK_CACHE[data_root] = (stat_key, loaded)
    return list(loaded)


def resolve_pack_asset_path(
    config: Config,
    pack_id: str,
    plugin_id: str,
    asset_path: str,
) -> Path | None:
    if pack_id == OFFICIAL_PACK_ID or "--" in pack_id or not PACK_ID_RE.match(pack_id):
        return None
    if not EXT_ID_RE.match(plugin_id):
        return None
    if not asset_path or "\\" in asset_path or "\x00" in asset_path or asset_path.startswith("/"):
        return None
    parts = PurePosixPath(asset_path).parts
    if not parts or any(part in ("", ".", "..") or part.startswith(".") for part in parts):
        return None
    assets_root = (packs_store_dir(config.data) / pack_id / "plugins" / plugin_id / "assets").resolve()
    if not assets_root.is_dir():
        return None
    target = assets_root.joinpath(*parts).resolve()
    if not target.is_relative_to(assets_root) or not target.is_file():
        return None
    if target.suffix.lower() not in ALLOWED_ASSET_EXTS:
        return None
    return target
