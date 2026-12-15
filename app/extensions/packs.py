from typing import Any

from app.config import Config
from app.extensions.pack_extension import (
    PackExtension,
    invalidate_pack_cache,
    load_pack_extensions,
    resolve_pack_asset_path,
)
from app.extensions.pack_lifecycle import (
    delete_pack,
    install_pack_from_zip,
    list_packs,
)
from app.extensions.pack_lifecycle import (
    install_pack_from_url as _install_pack_from_url,
)
from app.extensions.pack_lifecycle import (
    sync_pack as _sync_pack,
)
from app.extensions.pack_schema import (
    ALLOWED_ASSET_EXTS,
    ALLOWED_MOUNT_TAGS,
    ALLOWED_PACK_FIELD_KINDS,
    ALLOWED_SLOTS,
    MAX_ASSET_FILE_BYTES,
    MAX_ASSETS_PER_KIND,
    MAX_CONFIG_FIELDS,
    MAX_ICON_OVERRIDES,
    MAX_MANIFEST_BYTES,
    MAX_PACK_ARCHIVE_BYTES,
    MAX_PACK_EXTRACT_BYTES,
    MAX_PACK_ZIP_ENTRIES,
    MAX_PACKS,
    MAX_PLUGINS_PER_PACK,
    MAX_SELECT_OPTIONS,
    MAX_THEME_TOKENS,
    PackError,
    allowed_pages,
    allowed_targets,
    export_pack_contract,
)
from app.extensions.pack_validator import validate_pack_directory
from app.og import fetch_archive, validate_public_host


def install_pack_from_url(config: Config, url: str) -> dict[str, Any]:
    return _install_pack_from_url(
        config,
        url,
        validate_host_fn=validate_public_host,
        fetch_archive_fn=fetch_archive,
    )


def sync_pack(config: Config, pack_id: str) -> dict[str, Any]:
    return _sync_pack(
        config,
        pack_id,
        validate_host_fn=validate_public_host,
        fetch_archive_fn=fetch_archive,
    )


__all__ = [
    "ALLOWED_ASSET_EXTS",
    "ALLOWED_MOUNT_TAGS",
    "ALLOWED_PACK_FIELD_KINDS",
    "ALLOWED_SLOTS",
    "MAX_ASSETS_PER_KIND",
    "MAX_ASSET_FILE_BYTES",
    "MAX_CONFIG_FIELDS",
    "MAX_ICON_OVERRIDES",
    "MAX_MANIFEST_BYTES",
    "MAX_PACKS",
    "MAX_PACK_ARCHIVE_BYTES",
    "MAX_PACK_EXTRACT_BYTES",
    "MAX_PACK_ZIP_ENTRIES",
    "MAX_PLUGINS_PER_PACK",
    "MAX_SELECT_OPTIONS",
    "MAX_THEME_TOKENS",
    "PackError",
    "PackExtension",
    "allowed_pages",
    "allowed_targets",
    "delete_pack",
    "export_pack_contract",
    "fetch_archive",
    "install_pack_from_url",
    "install_pack_from_zip",
    "invalidate_pack_cache",
    "list_packs",
    "load_pack_extensions",
    "resolve_pack_asset_path",
    "sync_pack",
    "validate_pack_directory",
    "validate_public_host",
]
