PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, username TEXT NOT NULL, username_key TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS playable_cards (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS card_prints (
 id TEXT PRIMARY KEY, playable_id TEXT NOT NULL REFERENCES playable_cards(id), payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS formats (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS collection_items (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), print_id TEXT NOT NULL REFERENCES card_prints(id),
 quantity INTEGER NOT NULL CHECK(quantity>=0), condition TEXT NOT NULL,
 UNIQUE(user_id,print_id,condition)
);
CREATE TABLE IF NOT EXISTS decks (
 id TEXT PRIMARY KEY, owner_id TEXT REFERENCES users(id), name TEXT NOT NULL, archetype TEXT NOT NULL,
 format_id TEXT NOT NULL, origin TEXT NOT NULL, visibility TEXT NOT NULL CHECK(visibility IN ('public','private')),
 author TEXT NOT NULL, source_url TEXT, tournament TEXT, notes TEXT NOT NULL DEFAULT '', seed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS deck_items (
 deck_id TEXT NOT NULL REFERENCES decks(id) ON DELETE CASCADE, position INTEGER NOT NULL,
 playable_id TEXT NOT NULL REFERENCES playable_cards(id), quantity INTEGER NOT NULL CHECK(quantity>0),
 preferred_print_id TEXT REFERENCES card_prints(id), PRIMARY KEY(deck_id,position)
);
CREATE TABLE IF NOT EXISTS deck_reservations (
 deck_id TEXT NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
 collection_item_id TEXT NOT NULL REFERENCES collection_items(id), quantity INTEGER NOT NULL CHECK(quantity>0),
 PRIMARY KEY(deck_id,collection_item_id)
);
CREATE TABLE IF NOT EXISTS price_quotes (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), print_id TEXT NOT NULL REFERENCES card_prints(id),
 amount_cents INTEGER NOT NULL CHECK(amount_cents>=0), currency TEXT NOT NULL CHECK(currency='BRL'),
 provider TEXT NOT NULL, quoted_at TEXT NOT NULL, source_url TEXT, condition TEXT NOT NULL, manual INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS reservation_lot_idx ON deck_reservations(collection_item_id);
CREATE INDEX IF NOT EXISTS deck_owner_idx ON decks(owner_id);
CREATE INDEX IF NOT EXISTS quote_user_idx ON price_quotes(user_id);
CREATE TABLE IF NOT EXISTS imports (
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, imported_at TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_events (
 id INTEGER PRIMARY KEY, import_id INTEGER REFERENCES imports(id), state TEXT NOT NULL, detail TEXT NOT NULL, reviewed_at TEXT NOT NULL
);

