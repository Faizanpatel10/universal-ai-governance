"""Ordered todo list (GSD Core demo, phase 1: TODO-01, TODO-02)."""


class TodoList:
    def __init__(self):
        self._items = []

    def add(self, text):
        """TODO-01: append an open item."""
        self._items.append([text, False])

    def items(self):
        """TODO-01: every item as (text, done), in the order added."""
        return [(text, done) for text, done in self._items]

    def complete(self, position):
        """TODO-02: mark the item at position done; unknown positions raise IndexError."""
        if not 0 <= position < len(self._items):
            raise IndexError(f"no item at position {position}")
        self._items[position][1] = True
