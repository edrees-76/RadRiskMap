import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QLineEdit

from radriskmap import secure
from radriskmap.gui import login_background
from radriskmap.gui.auth_dialogs import LoginDialog
from radriskmap.gui.widgets import PasswordEdit, ResizableDialog, cover_rect
from radriskmap.secure import SecureStore


def test_password_eye_reveals_and_hides_again_on_clear_and_hide(qtbot):
    edit = PasswordEdit()
    qtbot.addWidget(edit)
    edit.show()
    edit.setText("secret")
    assert edit.echoMode() == QLineEdit.Password
    edit.reveal.setChecked(True)
    assert edit.echoMode() == QLineEdit.Normal
    edit.clear()
    assert edit.echoMode() == QLineEdit.Password and not edit.reveal.isChecked()
    edit.reveal.setChecked(True)
    edit.hide()
    assert edit.echoMode() == QLineEdit.Password


def test_resizable_dialog_has_maximize_button(qtbot):
    dialog = ResizableDialog()
    qtbot.addWidget(dialog)
    assert dialog.windowFlags() & Qt.WindowMaximizeButtonHint
    assert not dialog.windowFlags() & Qt.WindowContextHelpButtonHint
    assert dialog.isSizeGripEnabled()


@pytest.mark.parametrize("w,h", [(1920, 1080), (800, 1200), (1000, 1000)])
def test_cover_rect_keeps_aspect_and_stays_inside_image(w, h):
    target = QRectF(0, 0, 1536, 801)
    src = cover_rect(w, h, target)
    assert src.width() / src.height() == pytest.approx(target.width() / target.height())
    assert src.left() >= 0 and src.top() >= 0
    assert src.right() <= w + 1e-9 and src.bottom() <= h + 1e-9


def test_login_background_images_are_shipped():
    for mode in ("light", "dark"):
        assert login_background._load(mode) is not None


def test_login_dialog_maximizes_with_centred_card(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(secure, "SCRYPT_N", 1024)
    path = tmp_path / "ui.rrm"
    SecureStore.create(path, "admin", "", "ui test password 2026")[1].close()
    dialog = LoginDialog(SecureStore.read(path))
    qtbot.addWidget(dialog)
    flags = dialog.windowFlags()
    assert flags & Qt.WindowMaximizeButtonHint and flags & Qt.WindowMinimizeButtonHint
    assert isinstance(dialog.password, PasswordEdit)
    dialog.show()
    normal = dialog.size()
    dialog.showMaximized()
    qtbot.waitUntil(lambda: dialog.isMaximized() and dialog.card.width() == 480)
    qtbot.wait(50)
    assert dialog.width() > 480 and dialog.size() != normal
    dialog.showNormal()
    qtbot.waitUntil(lambda: not dialog.isMaximized())
    qtbot.waitUntil(lambda: dialog.card.maximumWidth() > 480)
    dialog.close()
