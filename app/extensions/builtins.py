from collections.abc import Callable

from app.extensions.base import Extension
from app.extensions.mascot import MascotExtension
from app.extensions.post_background import PostBackgroundExtension
from app.extensions.post_cover import PostCoverExtension
from app.extensions.resume_style import ResumeStyleExtension
from app.extensions.space_background import SpaceBackgroundExtension
from app.extensions.space_banner import SpaceBannerExtension
from app.extensions.space_layout import SpaceLayoutExtension


def register_builtins(register_fn: Callable[[Extension], None]) -> None:
    register_fn(PostCoverExtension())
    register_fn(PostBackgroundExtension())
    register_fn(MascotExtension())
    register_fn(SpaceBannerExtension())
    register_fn(SpaceBackgroundExtension())
    register_fn(SpaceLayoutExtension())
    register_fn(ResumeStyleExtension())
