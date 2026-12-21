import re
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from clipkey.auth_store import StoredSession, save_session
from clipkey.supabase_client import AuthError, SupabaseClient


def score_password(pw: str) -> tuple[int, str]:
    score = 0
    if len(pw) >= 8:
        score += 25
    if len(pw) >= 12:
        score += 15
    if re.search(r"[a-z]", pw) and re.search(r"[A-Z]", pw):
        score += 25
    if re.search(r"[0-9]", pw):
        score += 20
    if re.search(r"[^A-Za-z0-9]", pw):
        score += 15
    if score < 45:
        return score, "Weak — use 8+ chars with letters & numbers"
    if score < 75:
        return score, "Good"
    return min(score, 100), "Strong"


class LoginDialog(QDialog):
    def __init__(self, client: SupabaseClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.client = client
        self.result_session: Optional[StoredSession] = None
        self.setWindowTitle("ClipKey — Sign In")
        self.setMinimumWidth(420)
        self.setStyleSheet(
            """
            QDialog { background-color: #0f1117; color: #f3f4f6; font-family: 'Segoe UI'; }
            QLineEdit { background: #1a1d27; border: 1px solid #2e3446; border-radius: 8px; padding: 8px 10px; color: #fff; }
            QLineEdit:focus { border-color: #7c3aed; }
            QPushButton { background: #7c3aed; color: #fff; border: none; border-radius: 8px; padding: 10px 14px; font-weight: 600; }
            QPushButton:hover { background: #6d28d9; }
            QPushButton:disabled { background: #374151; color: #9ca3af; }
            QTabWidget::pane { border: 1px solid #252a38; border-radius: 10px; background: #141720; padding: 12px; }
            QTabBar::tab { background: #1a1d27; color: #9ca3af; padding: 8px 18px; border-top-left-radius: 8px; border-top-right-radius: 8px; }
            QTabBar::tab:selected { background: #7c3aed; color: #fff; }
            """
        )

        root = QVBoxLayout(self)
        header = QLabel("ClipKey")
        header.setStyleSheet("font-size: 24px; font-weight: 700; color: #c4b5fd;")
        sub = QLabel("Your personal 10s meme & clip keyboard synced across devices.")
        sub.setStyleSheet("color: #9ca3af; margin-bottom: 8px;")
        root.addWidget(header)
        root.addWidget(sub)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_login_tab(), "Log In")
        self.tabs.addTab(self._build_signup_tab(), "Create Account")
        root.addWidget(self.tabs)

        self._username_timer = QTimer(self)
        self._username_timer.setSingleShot(True)
        self._username_timer.timeout.connect(self._check_username_now)

    def _build_login_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        form = QFormLayout()

        self.login_user = QLineEdit()
        self.login_user.setPlaceholderText("Enter username or recovery email")
        self.login_pw = QLineEdit()
        self.login_pw.setEchoMode(QLineEdit.Password)
        self.login_pw.setPlaceholderText("Enter password")

        pw_row = QHBoxLayout()
        pw_row.addWidget(self.login_pw)
        show_btn = QPushButton("Show")
        show_btn.setCheckable(True)
        show_btn.setFixedWidth(64)
        show_btn.setStyleSheet("background: #252a38; padding: 8px;")
        show_btn.toggled.connect(lambda on: self.login_pw.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        pw_row.addWidget(show_btn)

        form.addRow("Username", self.login_user)
        form.addRow("Password", pw_row)
        layout.addLayout(form)

        self.login_remember = QCheckBox("Remember me on this PC (do not ask again)")
        self.login_remember.setChecked(True)
        layout.addWidget(self.login_remember)

        self.login_status = QLabel("")
        self.login_status.setWordWrap(True)
        self.login_status.setStyleSheet("color: #f87171;")
        layout.addWidget(self.login_status)

        self.login_btn = QPushButton("Sign In")
        self.login_btn.clicked.connect(self._on_login)
        layout.addWidget(self.login_btn)
        return w

    def _build_signup_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        form = QFormLayout()

        self.su_user = QLineEdit()
        self.su_user.setPlaceholderText("3-24 chars: letters, numbers, _")
        self.su_user.textChanged.connect(lambda: self._username_timer.start(400))
        self.su_user_status = QLabel("")
        self.su_user_status.setStyleSheet("font-size: 11px; color: #9ca3af;")

        self.su_email = QLineEdit()
        self.su_email.setPlaceholderText("Optional (for password recovery)")

        self.su_pw = QLineEdit()
        self.su_pw.setEchoMode(QLineEdit.Password)
        self.su_pw.setPlaceholderText("Min 8 chars, include letter & number")
        self.su_pw.textChanged.connect(self._update_pw_meter)

        self.su_pw2 = QLineEdit()
        self.su_pw2.setEchoMode(QLineEdit.Password)
        self.su_pw2.setPlaceholderText("Re-enter password")

        self.pw_meter = QProgressBar()
        self.pw_meter.setRange(0, 100)
        self.pw_meter.setTextVisible(False)
        self.pw_meter.setFixedHeight(6)
        self.pw_label = QLabel("")
        self.pw_label.setStyleSheet("font-size: 11px; color: #9ca3af;")

        form.addRow("Username *", self.su_user)
        form.addRow("", self.su_user_status)
        form.addRow("Recovery Email", self.su_email)
        form.addRow("Password *", self.su_pw)
        form.addRow("Confirm *", self.su_pw2)
        layout.addLayout(form)
        layout.addWidget(self.pw_meter)
        layout.addWidget(self.pw_label)

        self.su_remember = QCheckBox("Remember me on this PC (stay signed in)")
        self.su_remember.setChecked(True)
        layout.addWidget(self.su_remember)

        self.su_status = QLabel("")
        self.su_status.setWordWrap(True)
        self.su_status.setStyleSheet("color: #f87171;")
        layout.addWidget(self.su_status)

        self.su_btn = QPushButton("Create Account & Continue")
        self.su_btn.clicked.connect(self._on_signup)
        layout.addWidget(self.su_btn)
        return w

    def _update_pw_meter(self, text: str) -> None:
        val, desc = score_password(text)
        self.pw_meter.setValue(val)
        self.pw_label.setText(desc)

    def _check_username_now(self) -> None:
        u = self.su_user.text().strip()
        if len(u) < 3:
            self.su_user_status.setText("")
            return
        try:
            res = self.client.check_username_available(u)
            if res.get("available"):
                self.su_user_status.setText("Username available")
                self.su_user_status.setStyleSheet("font-size: 11px; color: #34d399;")
            else:
                self.su_user_status.setText(res.get("error") or "Username already taken")
                self.su_user_status.setStyleSheet("font-size: 11px; color: #f87171;")
        except Exception:
            self.su_user_status.setText("")

    def _handle_mfa_if_needed(self) -> bool:
        try:
            factors = self.client.list_mfa_factors()
            verified_totp = [f for f in factors if f.get("factor_type") == "totp" and f.get("status") == "verified"]
            if not verified_totp:
                return True
            from PySide6.QtWidgets import QInputDialog
            code, ok = QInputDialog.getText(self, "Two-Factor Verification", "Enter 6-digit code from your authenticator app:")
            if not ok or not code.strip():
                self.client.sign_out(False)
                return False
            self.client.verify_totp(verified_totp[0]["id"], code.strip())
            return True
        except Exception as exc:
            QMessageBox.warning(self, "2FA Failed", str(exc))
            self.client.sign_out(False)
            return False

    def _on_login(self) -> None:
        self.login_status.setText("")
        self.login_btn.setEnabled(False)
        try:
            sess = self.client.login(
                self.login_user.text().strip(),
                self.login_pw.text(),
                remember_me=self.login_remember.isChecked(),
            )
            if not self._handle_mfa_if_needed():
                return
            save_session(self.client.session or sess)
            self.result_session = self.client.session or sess
            self.accept()
        except AuthError as err:
            self.login_status.setText(str(err))
        except Exception as exc:
            self.login_status.setText(f"Connection error: {exc}")
        finally:
            self.login_btn.setEnabled(True)

    def _on_signup(self) -> None:
        self.su_status.setText("")
        pw = self.su_pw.text()
        if pw != self.su_pw2.text():
            self.su_status.setText("Passwords do not match.")
            return
        self.su_btn.setEnabled(False)
        try:
            sess = self.client.signup(
                username=self.su_user.text().strip(),
                password=pw,
                email=self.su_email.text().strip(),
                remember_me=self.su_remember.isChecked(),
            )
            save_session(sess)
            self.result_session = sess
            self.accept()
        except AuthError as err:
            self.su_status.setText(str(err))
        except Exception as exc:
            self.su_status.setText(f"Connection error: {exc}")
        finally:
            self.su_btn.setEnabled(True)
