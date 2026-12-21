import io
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from clipkey.supabase_client import SupabaseClient


class SecurityPanel(QWidget):
    signed_out = Signal()

    def __init__(self, client: SupabaseClient) -> None:
        super().__init__()
        self.client = client
        layout = QVBoxLayout(self)

        # Password group
        pw_box = QGroupBox("Change Password")
        pw_layout = QHBoxLayout(pw_box)
        self.new_pw = QLineEdit()
        self.new_pw.setEchoMode(QLineEdit.Password)
        self.new_pw.setPlaceholderText("New strong password (min 8 chars, letter + number)")
        pw_btn = QPushButton("Update Password")
        pw_btn.clicked.connect(self._on_change_pw)
        pw_layout.addWidget(self.new_pw, 1)
        pw_layout.addWidget(pw_btn)
        layout.addWidget(pw_box)

        # TOTP 2FA group
        mfa_box = QGroupBox("Two-Factor Authentication (Authenticator App)")
        mfa_layout = QVBoxLayout(mfa_box)
        self.mfa_status_lbl = QLabel("Checking 2FA status...")
        mfa_btn_row = QHBoxLayout()
        self.enroll_btn = QPushButton("Enable 2FA (TOTP)")
        self.enroll_btn.clicked.connect(self._on_enroll_mfa)
        self.disable_btn = QPushButton("Disable 2FA")
        self.disable_btn.clicked.connect(self._on_disable_mfa)
        mfa_btn_row.addWidget(self.enroll_btn)
        mfa_btn_row.addWidget(self.disable_btn)
        mfa_btn_row.addStretch()
        mfa_layout.addWidget(self.mfa_status_lbl)
        mfa_layout.addLayout(mfa_btn_row)
        layout.addWidget(mfa_box)

        # Audit log
        log_box = QGroupBox("Recent Login & Security Activity")
        log_layout = QVBoxLayout(log_box)
        self.events_list = QListWidget()
        refresh_btn = QPushButton("Refresh Activity")
        refresh_btn.clicked.connect(self.refresh)
        log_layout.addWidget(self.events_list)
        log_layout.addWidget(refresh_btn)
        layout.addWidget(log_box, 1)

        # Sign out actions
        signout_row = QHBoxLayout()
        out_local = QPushButton("Sign Out (This PC)")
        out_local.clicked.connect(lambda: self._sign_out(False))
        out_global = QPushButton("Sign Out All Devices")
        out_global.setStyleSheet("background: #b91c1c;")
        out_global.clicked.connect(lambda: self._sign_out(True))
        signout_row.addWidget(out_local)
        signout_row.addWidget(out_global)
        signout_row.addStretch()
        layout.addLayout(signout_row)

    def refresh(self) -> None:
        if not self.client.session:
            return
        try:
            factors = self.client.list_mfa_factors()
            verified = [f for f in factors if f.get("factor_type") == "totp" and f.get("status") == "verified"]
            if verified:
                self.mfa_status_lbl.setText("2FA Status: ENABLED (TOTP Authenticator)")
                self.enroll_btn.setEnabled(False)
                self.disable_btn.setEnabled(True)
            else:
                self.mfa_status_lbl.setText("2FA Status: Off (optional extra protection)")
                self.enroll_btn.setEnabled(True)
                self.disable_btn.setEnabled(False)
        except Exception:
            self.mfa_status_lbl.setText("2FA Status: Unavailable")

        try:
            events = self.client.fetch_security_events(25)
            self.events_list.clear()
            for ev in events:
                ts = str(ev.get("created_at", ""))[:19].replace("T", " ")
                etype = ev.get("event_type", "")
                ip = ev.get("ip_masked") or ""
                self.events_list.addItem(f"[{ts}] {etype} {ip}")
        except Exception:
            pass

    def _on_change_pw(self) -> None:
        pw = self.new_pw.text()
        if len(pw) < 8:
            QMessageBox.warning(self, "Weak Password", "Password must be at least 8 characters.")
            return
        try:
            self.client.change_password(pw)
            self.new_pw.clear()
            QMessageBox.information(self, "Updated", "Password updated successfully.")
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Error", str(exc))

    def _on_enroll_mfa(self) -> None:
        try:
            data = self.client.enroll_totp()
            uri = data["totp"]["uri"]
            factor_id = data["id"]

            import qrcode
            qr_img = qrcode.make(uri)
            buf = io.BytesIO()
            qr_img.save(buf, format="PNG")
            pix = QPixmap()
            pix.loadFromData(buf.getvalue())

            msg = QMessageBox(self)
            msg.setWindowTitle("Scan 2FA QR Code")
            msg.setText("Scan this QR code in Google Authenticator / Authy, then click OK to enter the 6-digit code.")
            msg.setIconPixmap(pix.scaled(220, 220, Qt.KeepAspectRatio))
            msg.exec()

            code, ok = QInputDialog.getText(self, "Verify 2FA", "Enter 6-digit code:")
            if ok and code.strip():
                self.client.verify_totp(factor_id, code.strip())
                self.client.log_security_event("mfa_enabled")
                QMessageBox.information(self, "2FA Enabled", "Two-factor authentication is now active.")
                self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "2FA Setup Error", str(exc))

    def _on_disable_mfa(self) -> None:
        try:
            factors = self.client.list_mfa_factors()
            for f in factors:
                if f.get("factor_type") == "totp":
                    self.client.unenroll_factor(f["id"])
            self.client.log_security_event("mfa_disabled")
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Error", str(exc))

    def _sign_out(self, global_scope: bool) -> None:
        self.client.sign_out(global_scope=global_scope)
        self.signed_out.emit()
