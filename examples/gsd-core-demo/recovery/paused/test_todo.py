"""Phase 1 tests. Each test names the GSD requirement it covers."""
import unittest

from todo import TodoList


class TodoListTests(unittest.TestCase):
    def test_items_keep_their_order(self):
        """TODO-01: items come back in the order they were added, all open."""
        todos = TodoList()
        for text in ("write spec", "write tests", "write code"):
            todos.add(text)
        self.assertEqual(todos.items(), [("write spec", False), ("write tests", False), ("write code", False)])

    def test_complete_marks_one_item(self):
        """TODO-02: complete(position) marks only that item done."""
        todos = TodoList()
        todos.add("a")
        todos.add("b")
        todos.complete(1)
        self.assertEqual(todos.items(), [("a", False), ("b", True)])

    def test_unknown_position_is_rejected(self):
        """TODO-02: a position outside the list raises IndexError."""
        todos = TodoList()
        todos.add("a")
        for position in (1, -1):
            with self.assertRaises(IndexError):
                todos.complete(position)


if __name__ == "__main__":
    unittest.main()
