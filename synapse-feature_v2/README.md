# SYNAPSE

Desktop application for idea development.

## Added in this branch

- Light/dark theme and global font-size setting.
- Settings dialog for database file, global hotkey, idea inactivity reminders and idea-of-the-day notification.
- Global search (`Ctrl+K`) over idea titles and descriptions.
- Workspace minimap dock with current viewport rectangle.
- Saved workspace zoom and center between application launches.
- Inactivity reminders via system tray; last activity is updated when an idea is created or opened for editing.
- Existing rubber-band selection of multiple cards is retained.

## Settings and data

Preferences are stored in Qt `QSettings` (Windows registry/application settings), not in the idea database.
The SQLite database defaults to `%USERPROFILE%\.idea_app\ideas.db`.

Changing the database path switches the active database; it does not move or copy records. Keep a backup before switching if you need to transfer data.

## Hotkeys

- `Ctrl+N` — new idea
- `Ctrl+R` — random idea
- `Ctrl+P` — random pair
- `Ctrl+K` — global search
- `Ctrl+Shift+I` — global quick idea input by default (customizable in settings)
- `Ctrl+Mouse wheel` — zoom workspace
- `Ctrl+0` — reset zoom
- `Ctrl+F` — fit workspace

