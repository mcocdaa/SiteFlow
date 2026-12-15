import json
import re
from collections.abc import Collection
from pathlib import Path, PurePosixPath
from typing import Any, Literal, cast
from urllib.parse import urlparse

from app.extensions.base import (
    ALLOWED_OVERRIDE_ICONS,
    ALLOWED_THEME_TOKENS,
    COLOR_THEME_TOKENS,
    EXT_ID_RE,
    FONT_THEME_TOKENS,
    LENGTH_THEME_TOKENS,
    MAX_THEME_TOKEN_LEN,
    OFFICIAL_PACK_ID,
    PACK_ID_RE,
    SHADOW_THEME_TOKENS,
    ConfigField,
    ConfigOption,
    PageKind,
    TargetType,
    sanitize_bool,
    sanitize_choice,
    sanitize_float,
    sanitize_int,
    sanitize_text,
    sanitize_theme_tokens,
)
from app.plugins.base import InvalidContent
from app.surface import CAPABILITIES, Capability
from app.uploads import _SVG_FORBIDDEN_TAGS, MAX_EXPANSION_RATIO, MAX_SVG_DEPTH, MAX_SVG_ELEMENTS

MAX_PACKS = 20
MAX_PLUGINS_PER_PACK = 30
MAX_PACK_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_PACK_EXTRACT_BYTES = 20 * 1024 * 1024
MAX_PACK_ZIP_ENTRIES = 300
MAX_ASSET_FILE_BYTES = 256 * 1024
MAX_MANIFEST_BYTES = 256 * 1024
MAX_ASSETS_PER_KIND = 5
MAX_CONFIG_FIELDS = 20
MAX_SELECT_OPTIONS = 30
MAX_THEME_TOKENS = 30
MAX_ICON_OVERRIDES = 30

ALLOWED_ASSET_EXTS = frozenset(
    {".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".woff2", ".json"}
)
ALLOWED_PACK_FIELD_KINDS = frozenset({"select", "text", "textarea", "number", "range", "boolean"})
ALLOWED_MOUNT_TAGS = frozenset({"div", "aside", "section", "span"})
ALLOWED_SLOTS = frozenset(
    {
        "body_start",
        "main_start",
        "body_end",
        "header",
        "aside",
        "overlay",
        "footer",
        "title_deco",
        "none",
    }
)

SEMVER_RE = re.compile(r"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:-[a-zA-Z0-9.-]{1,32})?$")
ICON_RE = re.compile(r"^[a-z0-9-]{1,32}$")
PLUGIN_PATH_RE = re.compile(r"^plugins/([a-z][a-z0-9_]{1,31})$")
FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
SAFE_CSS_CLASS_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{0,48}$")
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class PackError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def allowed_targets() -> tuple[str, ...]:
    from app.plugins import registry as plugins_registry

    return plugins_registry.extensible_types()


def allowed_pages() -> tuple[str, ...]:
    from app.plugins import registry as plugins_registry

    return plugins_registry.all_pages()


def default_pages_for_targets(targets: Collection[TargetType]) -> tuple[PageKind, ...]:
    from app.plugins import registry as plugins_registry

    return plugins_registry.pages_for_targets(targets)


def read_json_file(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        raise PackError(f"缺少有效的 {label}", 422)
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise PackError(f"{label} 文件过大", 422)
    try:
        raw = path.read_text(encoding="utf-8")
        parsed = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PackError(f"{label} 不是合法的 UTF-8 JSON", 422) from exc
    if not isinstance(parsed, dict):
        raise PackError(f"{label} 根节点必须是 JSON 对象", 422)
    return parsed


def require_str(
    obj: dict[str, Any],
    key: str,
    label: str,
    *,
    min_len: int = 0,
    max_len: int = 200,
    required: bool = False,
) -> str:
    val = obj.get(key)
    if val is None:
        if required:
            raise PackError(f"清单缺少必填字段 {label}", 422)
        return ""
    if not isinstance(val, str):
        raise PackError(f"清单字段 {label} 必须是文本", 422)
    cleaned = val.strip()
    if len(cleaned) < min_len or len(cleaned) > max_len:
        raise PackError(f"清单字段 {label} 长度超出限制（{min_len}~{max_len}）", 422)
    if CONTROL_RE.search(cleaned.replace("\n", "").replace("\r", "")):
        raise PackError(f"清单字段 {label} 包含非法控制字符", 422)
    return cleaned


def validate_pack_id(pack_id: str) -> str:
    if pack_id == OFFICIAL_PACK_ID:
        raise PackError("不能使用官方保留插件包标识", 400)
    if not PACK_ID_RE.match(pack_id) or "--" in pack_id:
        raise PackError("插件包标识格式不正确（仅允许小写字母、数字和单个连字符，长度 2-32）", 422)
    return pack_id


def validate_homepage(raw: object) -> str:
    if raw is None or raw == "":
        return ""
    if not isinstance(raw, str):
        raise PackError("插件包主页地址必须是文本", 422)
    text = raw.strip()
    if len(text) > 300 or CONTROL_RE.search(text):
        raise PackError("插件包主页地址格式不正确", 422)
    parsed = urlparse(text)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise PackError("插件包主页地址仅支持 http(s)://", 422)
    return text


def normalize_asset_rel(raw: object, expected_suffix: str) -> str:
    if not isinstance(raw, str):
        raise PackError("插件资源路径必须是文本", 422)
    cleaned = raw.strip().replace("\\", "/").removeprefix("assets/")
    if not cleaned or cleaned.startswith("/") or "\x00" in cleaned or ":" in cleaned:
        raise PackError("插件资源路径不合法", 422)
    parts = PurePosixPath(cleaned).parts
    if not parts or any(part in ("", ".", "..") or part.startswith(".") for part in parts):
        raise PackError("插件资源路径包含非法片段", 422)
    rel = PurePosixPath(*parts).as_posix()
    if not rel.lower().endswith(expected_suffix):
        raise PackError(f"插件资源路径必须以 {expected_suffix} 结尾", 422)
    return rel


def parse_pack_tokens(raw_tokens: object, local_id: str) -> dict[str, str]:
    if raw_tokens is None:
        return {}
    if not isinstance(raw_tokens, dict) or len(raw_tokens) > MAX_THEME_TOKENS:
        raise PackError(f"插件 {local_id} 的 tokens 必须是对象且不超过 {MAX_THEME_TOKENS} 项", 422)
    try:
        return sanitize_theme_tokens(raw_tokens, strict=True)
    except InvalidContent as exc:
        raise PackError(f"插件 {local_id} 的 tokens 校验失败：{exc}", 422) from exc


def parse_pack_icon_overrides(raw_overrides: object, local_id: str) -> dict[str, str]:
    if raw_overrides is None:
        return {}
    if not isinstance(raw_overrides, dict) or len(raw_overrides) > MAX_ICON_OVERRIDES:
        raise PackError(
            f"插件 {local_id} 的 icon_overrides 必须是对象且不超过 {MAX_ICON_OVERRIDES} 项",
            422,
        )
    out: dict[str, str] = {}
    for key, raw_path in raw_overrides.items():
        if not isinstance(key, str) or key.strip() not in ALLOWED_OVERRIDE_ICONS:
            raise PackError(f"插件 {local_id} 声明了不支持的图标覆盖名称：{key}", 422)
        if not isinstance(raw_path, str):
            raise PackError(f"插件 {local_id} 的图标覆盖路径必须是文本", 422)
        stripped = raw_path.strip()
        if (
            stripped.startswith(("/", "\\"))
            or "://" in stripped
            or ".." in stripped.replace("\\", "/").split("/")
        ):
            raise PackError(f"插件 {local_id} 的图标覆盖路径不合法：{raw_path}", 422)
        rel = normalize_asset_rel(stripped, ".svg")
        out[key.strip()] = rel
    return out


def parse_capabilities_field(
    raw: object,
    field_name: str,
    local_id: str,
) -> frozenset[Capability] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise PackError(f"插件 {local_id} 的 {field_name} 必须是能力位列表", 422)
    parsed: set[Capability] = set()
    for item in raw:
        if not isinstance(item, str) or item not in CAPABILITIES:
            raise PackError(f"插件 {local_id} 的 {field_name} 包含不支持的能力位：{item}", 422)
        parsed.add(cast(Capability, item))
    return frozenset(parsed)


def parse_plugin_targeting(
    manifest: dict[str, Any],
    local_id: str,
) -> tuple[
    tuple[TargetType, ...],
    frozenset[Capability] | None,
    frozenset[Capability] | None,
    tuple[PageKind, ...],
]:
    from app.plugins import registry as plugins_registry

    req = parse_capabilities_field(manifest.get("requires"), "requires", local_id)
    exc = parse_capabilities_field(manifest.get("excludes"), "excludes", local_id)
    if req is not None and exc is not None and not req.isdisjoint(exc):
        conflict = ", ".join(sorted(req & exc))
        raise PackError(f"插件 {local_id} 的 requires 与 excludes 存在冲突能力位：{conflict}", 422)

    valid_targets = allowed_targets()
    raw_targets = manifest.get("targets")
    targets: list[TargetType] = []
    if raw_targets is None:
        if req is None and exc is None:
            raise PackError(f"插件 {local_id} 必须声明 targets 或 requires/excludes", 422)
        targets = list(plugins_registry.matching_types(req or frozenset(), exc or frozenset()))
    else:
        if not isinstance(raw_targets, list) or not raw_targets:
            raise PackError(f"插件 {local_id} 必须声明至少一个适用目标空间", 422)
        for t in raw_targets:
            if not isinstance(t, str) or t not in valid_targets:
                raise PackError(f"插件 {local_id} 包含不受支持的目标空间：{t}", 422)
            if t not in targets:
                targets.append(t)

    valid_pages = allowed_pages()
    raw_pages = manifest.get("pages")
    if raw_pages is None:
        pages = list(default_pages_for_targets(targets)) if targets else list(valid_pages)
    else:
        if not isinstance(raw_pages, list) or not raw_pages:
            raise PackError(f"插件 {local_id} 的 pages 字段格式不正确", 422)
        pages = []
        for p in raw_pages:
            if not isinstance(p, str) or p not in valid_pages:
                raise PackError(f"插件 {local_id} 包含不受支持的页面类型：{p}", 422)
            if p not in pages:
                pages.append(p)

    return tuple(targets), req, exc, tuple(pages)


def parse_config_schema(
    raw_schema: object,
) -> tuple[list[dict[str, Any]], tuple[ConfigField, ...], dict[str, Any], set[str]]:
    if raw_schema is None:
        return [], (), {}, set()
    if not isinstance(raw_schema, list) or len(raw_schema) > MAX_CONFIG_FIELDS:
        raise PackError("插件 config_schema 格式不正确或字段数超过上限", 422)
    seen_keys: set[str] = set()
    normalized_raw: list[dict[str, Any]] = []
    fields: list[ConfigField] = []
    defaults: dict[str, Any] = {}
    int_fields: set[str] = set()
    for item in raw_schema:
        if not isinstance(item, dict):
            raise PackError("插件配置项定义必须是对象", 422)
        key = require_str(item, "key", "config_schema.key", min_len=1, max_len=40, required=True)
        if not FIELD_KEY_RE.match(key) or key in seen_keys:
            raise PackError(f"插件配置项 key 非法或重复：{key}", 422)
        seen_keys.add(key)
        kind = require_str(item, "kind", "config_schema.kind", min_len=1, max_len=20, required=True)
        if kind not in ALLOWED_PACK_FIELD_KINDS:
            raise PackError(f"外部插件不支持的配置字段类型：{kind}", 422)
        label_default = require_str(
            item,
            "label_default" if "label_default" in item else "label",
            f"config_schema.{key}.label",
            min_len=1,
            max_len=80,
            required=True,
        )
        label_key = require_str(item, "label_key", f"config_schema.{key}.label_key", max_len=80)
        help_default = require_str(
            item,
            "help_default" if "help_default" in item else "help",
            f"config_schema.{key}.help",
            max_len=200,
        )
        help_key = require_str(item, "help_key", f"config_schema.{key}.help_key", max_len=80)
        placeholder_default = require_str(
            item,
            "placeholder_default" if "placeholder_default" in item else "placeholder",
            f"config_schema.{key}.placeholder",
            max_len=120,
        )
        placeholder_key = require_str(
            item,
            "placeholder_key",
            f"config_schema.{key}.placeholder_key",
            max_len=80,
        )
        group = require_str(item, "group", f"config_schema.{key}.group", max_len=40)
        group_key = require_str(item, "group_key", f"config_schema.{key}.group_key", max_len=80)
        group_default = require_str(item, "group_default", f"config_schema.{key}.group_default", max_len=60)

        options: list[ConfigOption] = []
        raw_options_out: list[dict[str, str]] = []
        min_val: float | None = None
        max_val: float | None = None
        step_val: float | None = None
        max_length = 200
        raw_default = item.get("default")
        default_val: Any

        if kind == "select":
            raw_opts = item.get("options")
            if not isinstance(raw_opts, list) or not (1 <= len(raw_opts) <= MAX_SELECT_OPTIONS):
                raise PackError(f"选项字段 {key} 必须提供 1~{MAX_SELECT_OPTIONS} 个选项", 422)
            seen_opt_vals: set[str] = set()
            for opt in raw_opts:
                if not isinstance(opt, dict):
                    raise PackError(f"选项字段 {key} 的选项必须是对象", 422)
                opt_val = require_str(
                    opt, "value", f"{key}.options.value", min_len=1, max_len=60, required=True
                )
                if opt_val in seen_opt_vals:
                    raise PackError(f"选项字段 {key} 包含重复选项值：{opt_val}", 422)
                seen_opt_vals.add(opt_val)
                opt_label = require_str(
                    opt,
                    "label_default" if "label_default" in opt else "label",
                    f"{key}.options.label",
                    min_len=1,
                    max_len=80,
                    required=True,
                )
                opt_key = require_str(opt, "label_key", f"{key}.options.label_key", max_len=80)
                options.append(ConfigOption(opt_val, opt_key, opt_label))
                raw_options_out.append({"value": opt_val, "label_key": opt_key, "label_default": opt_label})
            first_opt = options[0].value
            default_val = sanitize_choice(raw_default, seen_opt_vals, first_opt)
        elif kind == "boolean":
            default_val = sanitize_bool(raw_default, False)
        elif kind in ("text", "textarea"):
            raw_max_len = item.get("max_length", 500 if kind == "textarea" else 200)
            if isinstance(raw_max_len, bool) or not isinstance(raw_max_len, int):
                raise PackError(f"字段 {key} 的 max_length 必须是整数", 422)
            max_length = min(max(raw_max_len, 1), 2000)
            default_val = sanitize_text(raw_default, max_length)
        else:
            raw_min = item.get("min_value", item.get("min"))
            raw_max = item.get("max_value", item.get("max"))
            raw_step = item.get("step")
            if raw_min is not None:
                if isinstance(raw_min, bool) or not isinstance(raw_min, (int, float)):
                    raise PackError(f"字段 {key} 的最小值必须是数字", 422)
                min_val = float(raw_min)
            if raw_max is not None:
                if isinstance(raw_max, bool) or not isinstance(raw_max, (int, float)):
                    raise PackError(f"字段 {key} 的最大值必须是数字", 422)
                max_val = float(raw_max)
            if min_val is not None and max_val is not None and min_val > max_val:
                raise PackError(f"字段 {key} 的最小值不能大于最大值", 422)
            if raw_step is not None:
                if isinstance(raw_step, bool) or not isinstance(raw_step, (int, float)) or raw_step <= 0:
                    raise PackError(f"字段 {key} 的步进值必须是正数", 422)
                step_val = float(raw_step)
            low_f = min_val if min_val is not None else 0.0
            high_f = max_val if max_val is not None else 100.0
            if kind == "number" and (
                (step_val is None or step_val == 1.0)
                and (
                    raw_default is None
                    or (isinstance(raw_default, int) and not isinstance(raw_default, bool))
                )
            ):
                int_fields.add(key)
                low_i = int(low_f)
                high_i = int(high_f)
                default_val = sanitize_int(raw_default, low_i, low=low_i, high=high_i)
            else:
                default_val = sanitize_float(raw_default, low_f, low=low_f, high=high_f, step=step_val)

        field_kind = cast(
            Literal["select", "text", "textarea", "number", "range", "boolean"],
            kind,
        )
        field_obj = ConfigField(
            key=key,
            kind=field_kind,
            label_key=label_key,
            label_default=label_default,
            help_key=help_key,
            help_default=help_default,
            placeholder_key=placeholder_key,
            placeholder_default=placeholder_default,
            options=tuple(options),
            min_value=min_val,
            max_value=max_val,
            step=step_val,
            max_length=max_length,
            group=group,
            group_key=group_key,
            group_default=group_default,
        )
        fields.append(field_obj)
        defaults[key] = default_val
        normalized_raw.append(
            {
                "key": key,
                "kind": kind,
                "label_key": label_key,
                "label_default": label_default,
                "help_key": help_key,
                "help_default": help_default,
                "placeholder_key": placeholder_key,
                "placeholder_default": placeholder_default,
                "options": raw_options_out,
                "min_value": min_val,
                "max_value": max_val,
                "step": step_val,
                "max_length": max_length,
                "group": group,
                "group_key": group_key,
                "group_default": group_default,
                "default": default_val,
            }
        )
    return normalized_raw, tuple(fields), defaults, int_fields


def validate_mount(raw_mount: object, slot: str) -> dict[str, str]:
    if raw_mount is None:
        return {"tag": "div", "class": "", "aria_label": ""} if slot != "none" else {}
    if not isinstance(raw_mount, dict):
        raise PackError("插件 mount 配置必须是对象", 422)
    tag = require_str(raw_mount, "tag", "mount.tag", max_len=20) or "div"
    if tag not in ALLOWED_MOUNT_TAGS:
        raise PackError(f"插件 mount.tag 不受支持：{tag}", 422)
    raw_class = require_str(raw_mount, "class", "mount.class", max_len=200)
    classes: list[str] = []
    if raw_class:
        tokens = raw_class.split()
        if len(tokens) > 8:
            raise PackError("插件 mount.class 类名数量超过上限", 422)
        for token in tokens:
            if not SAFE_CSS_CLASS_RE.match(token):
                raise PackError(f"插件 mount.class 包含非法类名：{token}", 422)
            classes.append(token)
    aria_label = require_str(raw_mount, "aria_label", "mount.aria_label", max_len=80)
    return {"tag": tag, "class": " ".join(classes), "aria_label": aria_label}


def export_pack_contract() -> dict[str, Any]:
    return {
        "contract_version": 1,
        "schema_version": 1,
        "limits": {
            "max_packs": MAX_PACKS,
            "max_plugins_per_pack": MAX_PLUGINS_PER_PACK,
            "max_pack_archive_bytes": MAX_PACK_ARCHIVE_BYTES,
            "max_pack_extract_bytes": MAX_PACK_EXTRACT_BYTES,
            "max_pack_zip_entries": MAX_PACK_ZIP_ENTRIES,
            "max_expansion_ratio": MAX_EXPANSION_RATIO,
            "max_asset_file_bytes": MAX_ASSET_FILE_BYTES,
            "max_manifest_bytes": MAX_MANIFEST_BYTES,
            "max_assets_per_kind": MAX_ASSETS_PER_KIND,
            "max_config_fields": MAX_CONFIG_FIELDS,
            "max_select_options": MAX_SELECT_OPTIONS,
            "max_theme_tokens": MAX_THEME_TOKENS,
            "max_theme_token_len": MAX_THEME_TOKEN_LEN,
            "max_icon_overrides": MAX_ICON_OVERRIDES,
            "max_svg_elements": MAX_SVG_ELEMENTS,
            "max_svg_depth": MAX_SVG_DEPTH,
        },
        "allowlists": {
            "targets": sorted(allowed_targets()),
            "pages": sorted(allowed_pages()),
            "capabilities": sorted(CAPABILITIES),
            "slots": sorted(ALLOWED_SLOTS),
            "mount_tags": sorted(ALLOWED_MOUNT_TAGS),
            "field_kinds": sorted(ALLOWED_PACK_FIELD_KINDS),
            "asset_exts": sorted(ALLOWED_ASSET_EXTS),
            "override_icons": sorted(ALLOWED_OVERRIDE_ICONS),
        },
        "theme_tokens": {
            "all": sorted(ALLOWED_THEME_TOKENS),
            "color": sorted(COLOR_THEME_TOKENS),
            "length": sorted(LENGTH_THEME_TOKENS),
            "font": sorted(FONT_THEME_TOKENS),
            "shadow": sorted(SHADOW_THEME_TOKENS),
        },
        "patterns": {
            "pack_id": PACK_ID_RE.pattern,
            "ext_id": EXT_ID_RE.pattern,
            "semver": SEMVER_RE.pattern,
            "icon": ICON_RE.pattern,
            "plugin_path": PLUGIN_PATH_RE.pattern,
            "field_key": FIELD_KEY_RE.pattern,
            "safe_css_class": SAFE_CSS_CLASS_RE.pattern,
        },
        "svg": {
            "forbidden_tags": sorted(_SVG_FORBIDDEN_TAGS),
        },
    }
