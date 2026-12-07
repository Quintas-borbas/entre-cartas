"""�nico esquema SQLite do backend, definido em schema.sql."""
from pathlib import Path
import sqlite3


def connect(path):
    if str(path) != ':memory:':
        Path(path).resolve().parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), check_same_thread=False, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.executescript(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))
    connection.execute('PRAGMA busy_timeout=15000')
    return connection

