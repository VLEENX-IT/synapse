import sys
from PySide6.QtWidgets import QApplication

from core.models import init_db
from ui.main_window import MainWindow


def main():
    init_db()

    app = QApplication(sys.argv)
    app.setApplicationName("SYNAPSE")
    app.setQuitOnLastWindowClosed(False)

    window = MainWindow(app)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()