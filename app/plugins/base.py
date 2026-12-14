from collections.abc import Mapping
from typing import Any, Protocol

from fastapi import Request, Response
from sqlalchemy.orm import Session

from app.models import Project
from app.surface import Capability


class InvalidContent(ValueError):
    pass


class AppPlugin(Protocol):
    type: str
    label: str
    icon: str
    leaf: bool
    content_editable: bool
    admin_template: str | None
    capabilities: frozenset[Capability]
    pages: tuple[str, ...]
    media_namespace: str
    content_label: str

    def default_content(self) -> dict[str, Any]: ...

    def validate_content(self, raw: str) -> dict[str, Any]: ...

    def parse_content(
        self,
        raw: str | dict[str, Any],
        *,
        strict: bool = False,
        project_slug: str | None = None,
        config: Any = None,
    ) -> dict[str, Any]: ...

    def prepare_content_patch(
        self,
        existing: dict[str, Any],
        incoming: dict[str, Any],
        *,
        merge: bool = True,
    ) -> dict[str, Any]: ...

    def sync_project_meta(
        self,
        raw: str,
        *,
        title: str | None = None,
        description: str | None = None,
        project_slug: str | None = None,
        config: Any = None,
    ) -> dict[str, Any] | None: ...

    def render(self, request: Request, project: Project, db: Session) -> Response: ...

    def route(self, request: Request, project: Project, path: str, db: Session) -> Response | None: ...

    @property
    def assistant_defaults(self) -> Mapping[str, Any] | None: ...
