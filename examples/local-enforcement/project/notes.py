"""A small note store: the kind of code the enforcement rules look at, written the safe way."""
import json
import os
import sqlite3
import ssl
import subprocess
import urllib.request


def open_store(path=":memory:"):
    store = sqlite3.connect(path)
    store.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, author TEXT, body TEXT)")
    return store


def add_note(store, author, body):
    if not author.strip() or not body.strip():
        raise ValueError("a note needs an author and a text")
    return store.execute("INSERT INTO notes (author, body) VALUES (?, ?)", (author, body)).lastrowid


def notes_by(store, author):
    return [body for (body,) in store.execute("SELECT body FROM notes WHERE author = ? ORDER BY id", (author,))]


def import_notes(store, text):
    """Add notes from a JSON list of {"author": ..., "body": ...}. Returns how many."""
    notes = json.loads(text)
    for note in notes:
        add_note(store, note["author"], note["body"])
    return len(notes)


def line_count(path):
    return int(subprocess.run(["wc", "-l", "--", path], capture_output=True, text=True, check=True).stdout.split()[0])


def publish(url, text):
    """Send text to a server. The token comes from the environment."""
    request = urllib.request.Request(url, text.encode(), {"Authorization": f"Bearer {os.environ['NOTES_TOKEN']}"})
    return urllib.request.urlopen(request, context=ssl.create_default_context(), timeout=10).status
