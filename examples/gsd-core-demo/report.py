"""Report on a TodoList (GSD Core demo, phase 2: TODO-03)."""


def summary(todos):
    """TODO-03: "N open, M done" from TodoList.items()."""
    done = sum(1 for _text, finished in todos.items() if finished)
    return f"{len(todos.items()) - done} open, {done} done"
