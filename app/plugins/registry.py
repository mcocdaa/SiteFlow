from collections.abc import Collection
from typing import Any

from app.plugins.base import AppPlugin
from app.plugins.blog.plugin import BlogApp
from app.plugins.bottle.plugin import BottleApp
from app.plugins.resume.plugin import ResumeApp
from app.plugins.space import SpaceApp
from app.surface import Capability

_apps: dict[str, AppPlugin] = {}
_UNIVERSAL_CAPABILITY_BASIS: frozenset[Capability] = frozenset(
    {"has_content", "has_children", "is_personal_profile"}
)


def register(plugin: AppPlugin) -> None:
    _apps[plugin.type] = plugin


def get(app_type: str) -> AppPlugin | None:
    return _apps.get(app_type)


def all_apps() -> list[AppPlugin]:
    return list(_apps.values())


def extensible_types() -> tuple[str, ...]:
    return tuple(p.type for p in _apps.values() if isinstance(getattr(p, "capabilities", None), frozenset))


def capabilities_for(app_type: str) -> frozenset[Capability] | None:
    plugin = _apps.get(app_type)
    if plugin is None:
        return None
    caps = getattr(plugin, "capabilities", None)
    return caps if isinstance(caps, frozenset) else None


def all_pages() -> tuple[str, ...]:
    ordered: list[str] = []
    for plugin in _apps.values():
        for page in getattr(plugin, "pages", ()):
            if page not in ordered:
                ordered.append(page)
    return tuple(ordered)


def pages_for_targets(targets: Collection[str]) -> tuple[str, ...]:
    target_set = set(targets)
    ordered: list[str] = []
    for plugin in _apps.values():
        if plugin.type not in target_set:
            continue
        for page in getattr(plugin, "pages", ()):
            if page not in ordered:
                ordered.append(page)
    return tuple(ordered)


def target_for_page(page: str) -> str | None:
    for plugin in _apps.values():
        if page in getattr(plugin, "pages", ()):
            return plugin.type
    return None


def capabilities_for_page(page: str) -> frozenset[Capability] | None:
    target = target_for_page(page)
    return capabilities_for(target) if target is not None else None


def media_namespaces() -> frozenset[str]:
    namespaces: set[str] = {"ext"}
    for plugin in _apps.values():
        ns = getattr(plugin, "media_namespace", "")
        if isinstance(ns, str) and ns:
            namespaces.add(ns)
    return frozenset(namespaces)


def matching_types(
    requires: frozenset[Capability],
    excludes: frozenset[Capability] = frozenset(),
) -> tuple[str, ...]:
    matched: list[str] = []
    for plugin in _apps.values():
        caps = getattr(plugin, "capabilities", None)
        if isinstance(caps, frozenset) and requires.issubset(caps) and excludes.isdisjoint(caps):
            matched.append(plugin.type)
    return tuple(matched)


def infer_capabilities_for_targets(
    targets: Collection[str],
) -> tuple[frozenset[Capability], frozenset[Capability]]:
    app_caps: dict[str, frozenset[Capability]] = {
        p.type: p.capabilities
        for p in _apps.values()
        if isinstance(getattr(p, "capabilities", None), frozenset)
    }
    target_set = frozenset(t for t in targets if t in app_caps)
    if not target_set or target_set == frozenset(app_caps):
        return frozenset(), frozenset()

    common = set.intersection(*(set(app_caps[t]) for t in target_set))
    others = [app_caps[t] for t in app_caps if t not in target_set]
    distinguishing = frozenset(c for c in common if all(c not in oc for oc in others))
    if distinguishing:
        return distinguishing, frozenset()

    union_caps = frozenset().union(*(app_caps[t] for t in target_set))
    if _UNIVERSAL_CAPABILITY_BASIS.issubset(union_caps):
        return frozenset(), frozenset()

    excluded: set[Capability] = set()
    for oc in others:
        unique_to_other = [c for c in oc if c not in union_caps]
        if unique_to_other:
            excluded.add(min(unique_to_other))
    return frozenset(), frozenset(excluded)


def assistant_defaults_for(app_type: str) -> dict[str, Any] | None:
    plugin = _apps.get(app_type)
    if plugin is None:
        return None
    defaults = getattr(plugin, "assistant_defaults", None)
    return dict(defaults) if isinstance(defaults, dict) else None


register(SpaceApp())
register(ResumeApp())
register(BlogApp())
register(BottleApp())
