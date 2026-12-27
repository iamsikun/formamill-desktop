"""Register the FormaMill workbench with the CAD engine."""
from pathlib import Path
import sys

import FreeCAD as App


if App.ConfigGet("Application") == "FormaMill":
    # Leave signed Mac resources and removable Windows drives intact. FreeCAD can ignore PYTHON* variables.
    sys.dont_write_bytecode = True
    # The packaged app has its own Start page.
    start = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Start")
    start.SetBool("ShowOnStartup", False)
    start.SetBool("FirstStart2024", False)
    start.SetBool("ShowExamples", False)
    App.ParamGet("User parameter:BaseApp/Preferences/General").SetBool("ShowVersionInTitle", False)
    from formamill.shell import apply_view_theme

    apply_view_theme()
    # Keep the engine's Tasks panel out of the floating overlay over the 3D view; task dialogs then open
    # inside the Model panel when an engineer uses one.
    docks = App.ParamGet("User parameter:BaseApp/MainWindow/DockWindows")
    docks.SetBool("Std_TaskView", False)
    overlay = docks.GetGroup("OverlayRight")
    overlay.SetString("Widgets", ",".join(w for w in overlay.GetString("Widgets", "").split(",") if w and w != "Tasks"))

import formamill


class FormaMillWorkbench(Workbench):
    MenuText = "FormaMill"
    ToolTip = "Furniture design and manufacturing review"

    def Initialize(self):
        from formamill.workbench import Actions

        self.actions = Actions()
        groups = self.actions.register()
        self.appendToolbar("FormaMill", groups["toolbar"])
        self.appendMenu("FormaMill", groups["menu"])
        from formamill.shell import install

        self.shell = install(self.actions)

    def Activated(self):
        self.actions.activate_assistant()
        if self.shell:
            self.shell.schedule()       # the engine restores its own toolbars on activation

    def Deactivated(self):
        self.actions.deactivate_assistant()

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FormaMillWorkbench.Icon = str(Path(formamill.__file__).resolve().parents[1]
                              / "desktop" / "FormaMill" / "assets" / "formamill.png")
Gui.addWorkbench(FormaMillWorkbench())

from formamill.workbench import install_reveal_observer  # noqa: E402

install_reveal_observer()
