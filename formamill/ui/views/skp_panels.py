"""Explicit panel selection. No automatic inclusion in the manufacturing scope."""
from PySide6 import QtCore, QtWidgets as Qt
from ...desktop_locale import local


def choose_panels(parent, scan):
    dialog = Qt.QDialog(parent)
    dialog.setWindowTitle(local("Review SketchUp boxes", "复核 SketchUp 长方体"))
    dialog.resize(980, 650)
    layout = Qt.QVBoxLayout(dialog)
    hint = Qt.QLabel(local(
        "Select only actual panels and confirm the local thickness axis for each. Dimensions are in mm. "
        "The new project lays them flat, outside the cut scope. Confirm materials, faces, grain and machining separately.",
        "仅勾选实际板件，逐件指定板厚对应的局部轴。单位为毫米。新工程将板件平铺，默认不计入拆单。"
        "请另行核实材料、正反面、纹理及加工要求。"))
    hint.setWordWrap(True)
    layout.addWidget(hint)
    search = Qt.QLineEdit()
    search.setPlaceholderText(local("Filter by path, name, material or dimension", "按路径、名称、材料或尺寸筛选"))
    layout.addWidget(search)
    rows = scan["candidates"]
    table = Qt.QTableWidget(len(rows), 7)
    table.setHorizontalHeaderLabels([local("Use · path", "选用 · 路径"), local("Component", "构件"),
        local("Material hint", "材质提示"), "X", "Y", "Z", local("Thickness", "板厚")])
    table.setEditTriggers(Qt.QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(Qt.QAbstractItemView.SelectRows)
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    layout.addWidget(table, 1)
    status = Qt.QLabel()
    layout.addWidget(status)
    buttons = Qt.QDialogButtonBox(Qt.QDialogButtonBox.Ok | Qt.QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    checked = QtCore.Qt.Checked
    choices, texts = [], []

    def update(*_):
        count = missing = 0
        for item, axis in choices:
            if item.checkState() == checked:
                count += 1
                missing += axis.currentIndex() == 0
        status.setText(local(f"{count} selected · {missing} missing thickness axis",
                             f"已选 {count} 件 · {missing} 件待指定厚度轴"))
        buttons.button(Qt.QDialogButtonBox.Ok).setEnabled(count > 0 and not missing)

    for i, row in enumerate(rows):
        dims = [f"{v/1000:.3f}".rstrip("0").rstrip(".") for v in row["axes_um"]]
        values = [row["path"], row["instance_name"] or row["definition_name"] or "",
                  row["material_name"] or "", *dims]
        texts.append(" ".join(values).casefold())
        for j, text in enumerate(values):
            item = Qt.QTableWidgetItem(text)
            if not j:
                item.setCheckState(QtCore.Qt.Unchecked)
            table.setItem(i, j, item)
        combo = Qt.QComboBox()
        combo.addItems(["—", *[f"{k} · {v}" for k, v in zip("XYZ", dims)]])
        table.setCellWidget(i, 6, combo)
        choices.append((table.item(i, 0), combo))
        combo.currentIndexChanged.connect(update)
    for i, w in enumerate([220, 152, 158, 86, 86, 86, 120]):
        table.setColumnWidth(i, w)

    def filter_rows(text):
        for i, value in enumerate(texts):
            table.setRowHidden(i, text.casefold() not in value)

    search.textChanged.connect(filter_rows)
    table.itemChanged.connect(update)
    update()
    if dialog.exec() != Qt.QDialog.Accepted:
        return {}
    return {item.text(): axis.currentIndex()-1 for item, axis in choices if item.checkState() == checked}
