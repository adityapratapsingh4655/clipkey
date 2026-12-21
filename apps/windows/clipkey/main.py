import sys

from PySide6.QtWidgets import QApplication

from clipkey.auth_store import clear_session, load_session, save_session
from clipkey.local_vault import LocalVault
from clipkey.supabase_client import SupabaseClient
from clipkey.ui.login_dialog import LoginDialog
from clipkey.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    client = SupabaseClient()
    stored = load_session()
    authenticated = False

    if stored and stored.remember_me:
        try:
            refreshed = client.refresh_session(stored)
            save_session(refreshed)
            authenticated = True
        except Exception:
            clear_session()

    if not authenticated:
        dlg = LoginDialog(client)
        if dlg.exec() != LoginDialog.Accepted:
            return 0

    vault = LocalVault()
    win = MainWindow(client, vault)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
