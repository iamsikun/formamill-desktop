"""Assemble the FormaMill window: the shell plus every panel and page."""
from __future__ import annotations

from .inspector_view import InspectorView
from .library_view import LibraryView
from .outliner_view import OutlinerView
from .shell import MainShell
from .start_page import StartPage
from .viewport_view import ViewportController
from .assistant_view import AssistantController, ReviewCard
from .activity_view import ActivityView
from .palette_view import Palette
from .check_view import CheckController
from .make_view import MakeController


def build(actions):
    shell = MainShell(actions)
    shell.add_left_tab("tab.library", LibraryView(shell), "library")
    shell.outliner = OutlinerView(shell)
    shell.add_left_tab("tab.outliner", shell.outliner, "outliner")
    inspector = InspectorView(shell)
    for stage in ("design", "check", "quote", "make"):
        shell.set_panel("right", stage, inspector)
    shell.add_page("start", StartPage(shell))
    ViewportController(shell)
    Palette(shell)
    controller = AssistantController(shell)
    ReviewCard(shell, controller)
    shell.activity = ActivityView(shell, controller)
    shell.add_left_tab("tab.activity", shell.activity, "activity")
    shell.install_palette_field()
    CheckController(shell)
    MakeController(shell)
    shell.apply_navigation()
    return shell
