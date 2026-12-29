"""Keep FormaMill's controls and model-tree presentation in the desktop language."""
from __future__ import annotations

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtWidgets as Qt

from .freecad_host import ROOT
from .traditional_zh import TRADITIONAL

SIMPLIFIED_CHINESE = "Chinese (Simplified)"
TRADITIONAL_CHINESE = "Chinese (Traditional)"
ENGLISH = "English"
LANGUAGES = {ENGLISH: "English", SIMPLIFIED_CHINESE: "简体中文", TRADITIONAL_CHINESE: "繁體中文"}
_QT_CATALOGS = {SIMPLIFIED_CHINESE: "qtbase_zh_CN", TRADITIONAL_CHINESE: "qtbase_zh_TW"}
GENERAL = "User parameter:BaseApp/Preferences/General"
SAMPLE_LABEL = ("Synthetic five-part cabinet", "五件板示例柜")
FURNITURE_LABEL = ("FormaMill furniture", "FormaMill 家具")
_DOCKS = {
    "Model": ("Model", "模型"),
    "Tasks": ("Tasks", "任务"),
    "Selection view": ("Selection View", "选择视图"),
    "Report view": ("Report View", "报告视图"),
    "Python console": ("Python Console", "Python 控制台"),
}
_MODEL_TABS = (("View", "视图"), ("Data", "数据"))
# Callables run after every language refresh (the FormaMill shell retranslates its Home page here).
REFRESH_HOOKS = []

_ROLES = {
    "side-L": "左侧板", "side-R": "右侧板", "top": "顶板", "bottom": "底板",
    "back": "背板", "toe": "踢脚板", "board": "板件", "front": "前板",
    "left": "左侧板", "right": "右侧板", "glass": "玻璃",
    "inner-front": "内前板", "inner-back": "内后板",
    "mid": "固定层板", "end-L": "左端板", "back-2": "左背板", "toe-2": "左踢脚板", "blind-panel": "转角封板",
}
_DOOR_COMPONENTS = dict(left="左竖框", right="右竖框", top="上横框", bottom="下横框", glass="玻璃")


def chinese():
    return Gui.getLocale() in _QT_CATALOGS


def local(en, zh):
    language = Gui.getLocale()
    if language == TRADITIONAL_CHINESE:
        return TRADITIONAL.get(zh, zh)
    return zh if language == SIMPLIFIED_CHINESE else en


def language_code():
    """The desktop language as a code the Qt-free view models understand: en, zh-Hans or zh-Hant."""
    return {SIMPLIFIED_CHINESE: "zh-Hans", TRADITIONAL_CHINESE: "zh-Hant"}.get(Gui.getLocale(), "en")


def ui_text(key, **values):
    """A string of the new interface (formamill/ui/strings.py) in the desktop language."""
    from .ui.strings import text
    return text(key, language_code(), **values)


def board_label(role):
    if not chinese():
        return role
    kind, _, suffix = role.partition("-")
    if kind == "shelf":
        number = suffix.removeprefix("s")
        return f"{local('Shelf', '层板')} {number if number.isdecimal() else suffix}"
    if kind in {"divider", "rail"}:
        return f"{local(kind, '中立板' if kind == 'divider' else '挂衣杆')} {suffix[1:]}"
    if kind in {"drawer", "door"}:
        number, _, component = suffix.partition("-")
        name = "抽屉" if kind == "drawer" else "门板"
        labels = _ROLES if kind == "drawer" else _DOOR_COMPONENTS
        return f"{local(kind, name)} {number} {local(component, labels.get(component, component))}".rstrip()
    return local(role, _ROLES.get(role, role))


def set_language(language):
    if language not in LANGUAGES:
        language = ENGLISH
    App.ParamGet(GENERAL).SetString("Language", language)
    Gui.setLocale(language)


class DesktopLanguage(QtCore.QObject):
    """Retranslate host-managed actions after its native language-change event."""

    def __init__(self, window, commands):
        super().__init__(window)
        self.commands = commands
        self.trees = set()
        self.packaged = App.ConfigGet("Application") == "FormaMill"
        self.qt_translation = QtCore.QTranslator(self)
        self.qt_translations = QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.TranslationsPath)
        self.qt_language = ENGLISH
        self.update_actions = QtCore.QTimer(self, singleShot=True, interval=0)
        self.update_actions.timeout.connect(self.refresh)
        self.update_tree = QtCore.QTimer(self, singleShot=True, interval=0)
        self.update_tree.timeout.connect(self.refresh_tree)
        # The language change arrives at the main window. The engine's own preferences combo boxes, which this filter
        # trims to three languages, only exist in engineering mode, so the application-wide watch is switched on there
        # only (watch_application); a Python filter on every event slows the whole interface.
        window.installEventFilter(self)
        self.watching_application = False
        if not self.packaged or App.ParamGet("User parameter:BaseApp/Preferences/Mod/FormaMill").GetBool("EngineeringMode", False):
            self.watch_application(True)

        legacy = App.ParamGet("User parameter:BaseApp/Preferences/Mod/FormaMill")
        saved = App.ParamGet(GENERAL).GetString("Language", "")
        if self.packaged:
            default = SIMPLIFIED_CHINESE if legacy.GetBool("Chinese", False) else ENGLISH
            set_language(saved or default)
        legacy.RemBool("Chinese")
        self.update_actions.start()

    def watch_application(self, enabled):
        app = Qt.QApplication.instance()
        if enabled and not self.watching_application:
            app.installEventFilter(self)
        elif not enabled and self.watching_application:
            app.removeEventFilter(self)
        self.watching_application = enabled

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.LanguageChange and watched is self.parent():
            self.update_actions.start()
        elif self.packaged and event.type() == QtCore.QEvent.Show and isinstance(watched, Qt.QComboBox):
            parent = watched.parentWidget()
            if watched.objectName() == "Languages" or (
                parent is not None and parent.objectName() == "GeneralSettingsWidget"
                and watched.findData(QtCore.QByteArray(b"English")) >= 0
            ):
                self._limit_languages(watched)
        return False

    @staticmethod
    def _limit_languages(combo):
        current = combo.currentData()
        if not isinstance(current, QtCore.QByteArray):
            current = QtCore.QByteArray(Gui.getLocale().encode("ascii"))
        with QtCore.QSignalBlocker(combo):
            combo.clear()
            for language, label in LANGUAGES.items():
                combo.addItem(label, QtCore.QByteArray(language.encode("ascii")))
            combo.setCurrentIndex(max(0, combo.findData(current)))

    def refresh(self):
        language = Gui.getLocale()
        if self.packaged and language not in LANGUAGES:
            set_language(ENGLISH)
            language = ENGLISH
        if self.qt_language != language:
            self.qt_language = language
            Qt.QApplication.removeTranslator(self.qt_translation)
            catalog = _QT_CATALOGS.get(language)
            if catalog and self.qt_translation.load(catalog, self.qt_translations):
                Qt.QApplication.installTranslator(self.qt_translation)

        for name, command in self.commands.items():
            text = local(command.en, command.zh)
            for action in Gui.Command.get(name).getAction():
                action.setText(text)
                action.setToolTip(text)
                action.setStatusTip(text)

        for dock in self.parent().findChildren(Qt.QDockWidget):
            if labels := _DOCKS.get(dock.objectName()):
                dock.setWindowTitle(local(*labels))
            if dock.objectName() == "Model":
                for tabs in dock.findChildren(Qt.QTabWidget):
                    for i in range(tabs.count()):
                        for labels in _MODEL_TABS:
                            if tabs.tabText(i) in (*labels, TRADITIONAL.get(labels[1], labels[1])):
                                tabs.setTabText(i, local(*labels))

        for tree in self.parent().findChildren(Qt.QTreeWidget):
            if tree.metaObject().className() != "Gui::TreeWidget" or tree in self.trees:
                continue
            self.trees.add(tree)
            tree.model().rowsInserted.connect(lambda *_: self.update_tree.start())
            tree.model().dataChanged.connect(self._tree_changed)
        self.refresh_tree()
        for hook in list(REFRESH_HOOKS):
            hook()

    def _tree_changed(self, _top, _bottom, roles):
        if not roles or QtCore.Qt.DisplayRole in roles:
            self.update_tree.start()

    def refresh_tree(self):
        for tree in self.trees:
            with QtCore.QSignalBlocker(tree.model()):
                for i in range(tree.topLevelItemCount()):
                    document = tree.topLevelItem(i)
                    for j in range(document.childCount()):
                        furniture = document.child(j)
                        if furniture.text(2) == ROOT:
                            self._furniture(document, furniture)
            tree.viewport().update()

    @staticmethod
    def _furniture(document, item):
        def display(row, text):
            # The host handles EditRole as a document rename. DisplayRole is view-only.
            if row.text(0) != text:
                row.setData(0, QtCore.Qt.DisplayRole, text)

        def known(row, labels):
            if row is not None and row.text(0) in (*labels, TRADITIONAL.get(labels[1], labels[1])):
                display(row, local(*labels))
                return True
            return False

        known(item, FURNITURE_LABEL)
        sample = known(document, SAMPLE_LABEL)
        role_key = QtCore.Qt.UserRole + 32
        for i in range(item.childCount()):
            cabinet = item.child(i)
            if sample:
                known(cabinet, ("box", "示例柜"))
            for j in range(cabinet.childCount()):
                board = cabinet.child(j)
                stored = board.data(0, role_key)
                current = board.text(0)
                role = stored[0] if stored and current in stored else current
                translated = board_label(role)
                if current != translated:
                    board.setData(0, role_key, (role, translated))
                    display(board, translated)
