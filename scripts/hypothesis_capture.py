"""pytest plugin: record what Hypothesis executed, through its own observability callback.

Loaded by test_integrity.py with "-p hypothesis_capture"; not meant to be used alone. It writes the
JSON file named by UAG_PROPERTY_LOG: for every property test pytest collected, how many generated
examples passed, failed or were discarded, its outcome, and the last failing example. Hypothesis
replays the minimal example last, so that is the one it reports to the user.

If the project loads a settings profile of its own after this one, nothing is observed. The report
then shows zero examples, which test_results.py does not accept.
"""
import json
import os

from hypothesis import ObservabilityConfig, is_hypothesis_test, settings

properties = {}


def observed(observation):
    if observation.type != "test_case":
        return
    entry = properties.setdefault(observation.property, new_entry())
    entry[observation.status] = entry.get(observation.status, 0) + 1
    if observation.status == "failed":
        entry["counterexample"] = observation.representation
        entry["reproduce"] = observation.metadata.reproduction_decorator


def new_entry():
    return {"passed": 0, "failed": 0, "gave_up": 0, "outcome": "not run", "counterexample": None, "reproduce": None}


def pytest_configure(config):
    settings.register_profile("uag-capture", settings(), database=None, print_blob=True,
                              observability=ObservabilityConfig(coverage=False, callbacks=(observed,)))
    settings.load_profile("uag-capture")


def pytest_collection_modifyitems(config, items):
    """Run the property tests only, so that pytest's exit code is about them."""
    others = [item for item in items if not is_hypothesis_test(getattr(item, "obj", None))]
    items[:] = [item for item in items if item not in others]
    config.hook.pytest_deselected(items=others)
    for item in items:
        properties.setdefault(item.nodeid, new_entry())


def pytest_runtest_logreport(report):
    if report.nodeid in properties and (report.when == "call" or report.outcome != "passed"):
        properties[report.nodeid]["outcome"] = report.outcome


def pytest_sessionfinish():
    with open(os.environ["UAG_PROPERTY_LOG"], "w", encoding="utf-8") as handle:
        json.dump(properties, handle, indent=2)
