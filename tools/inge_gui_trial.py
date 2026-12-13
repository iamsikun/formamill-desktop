"""Open the synthetic IngeTrazo spike in its actual Qt application window."""
import json
import os
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

from core.i18n import current_language, set_language
from views.main_window import MainWindow


def main():
    out = Path(os.environ["FORMAMILL_TRIAL_OUT"])
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setOrganizationName("FormaMillTrial")
    app.setApplicationName("IngeTrazo")
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(out / "prefs"))
    set_language("en")
    window = MainWindow(defer_extensions=True)
    window.show()

    def check():
        status = {"status": "FAIL"}
        try:
            assert window.open_path((out / "F03.igz").resolve())
            assert window.viewport.scene.plugin_data["formamill"]["id"] == "SYN_F03"
            labels = [a.text().replace("&", "") for a in window.menuBar().actions()]
            assert any(s.startswith("File") for s in labels)
            status = {"status": "PASS", "language": current_language(), "menus": labels,
                      "native_objects": len(window.viewport.scene.groups)}
            window.grab().save(str(out / "english-window.png"))
        except Exception:
            import traceback
            status["error"] = traceback.format_exc()
        (out / "gui-trial.json").write_text(json.dumps(status, indent=2)+"\n")
        app.quit()

    QTimer.singleShot(250, check)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
