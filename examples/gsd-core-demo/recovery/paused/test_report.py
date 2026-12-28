"""Phase 2 tests. Each test names the GSD requirement it covers."""
import unittest

from report import summary
from todo import TodoList


class SummaryTests(unittest.TestCase):
    def test_counts_open_and_done(self):
        """TODO-03: a list with two open items and one done reads "2 open, 1 done"."""
        todos = TodoList()
        for text in ("a", "b", "c"):
            todos.add(text)
        todos.complete(0)
        self.assertEqual(summary(todos), "2 open, 1 done")

    def test_empty_list(self):
        """TODO-03: an empty list reads "0 open, 0 done"."""
        self.assertEqual(summary(TodoList()), "0 open, 0 done")


if __name__ == "__main__":
    unittest.main()
