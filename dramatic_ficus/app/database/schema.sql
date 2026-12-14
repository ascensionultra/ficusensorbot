PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS plants (
    telegram_user_id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    display_name TEXT NOT NULL,
    username TEXT,
    humidity INTEGER NOT NULL CHECK(humidity BETWEEN 0 AND 100),
    drama_level INTEGER NOT NULL CHECK(drama_level BETWEEN 1 AND 5),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_notification_at TEXT,
    last_notified_humidity INTEGER CHECK(last_notified_humidity BETWEEN 0 AND 100),
    notification_enabled INTEGER NOT NULL DEFAULT 1 CHECK(notification_enabled IN (0,1))
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_user_id INTEGER NOT NULL REFERENCES plants(telegram_user_id),
    event_type TEXT NOT NULL CHECK(event_type IN (
        'registered','humidity_set','watered','dried','natural_drying',
        'drama_changed','notification_sent')),
    old_value INTEGER,
    new_value INTEGER,
    message TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_events_user_id ON events(telegram_user_id, id DESC);
