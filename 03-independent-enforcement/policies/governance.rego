# Governance policies of Universal AI Governance, evaluated by Conftest.
#
# scripts/enforce.py passes the project's own files (uag-profile.json, requirements.json, claims/ and
# records/) and uag-facts.json, which it writes itself: which covered languages the project has, whether
# it is in a Git repository, and what the static and secret scans of the same run found. With --combine,
# input is a list of {path, contents}.
#
# These rules judge what the files say. They cannot tell whether a record is genuine: that a test really
# ran is a matter for the recorder and for review, not for a policy.
package main

import rego.v1

docs := {doc.path: doc.contents | some doc in input}

profile := object.get(docs, "uag-profile.json", {})

facts := object.get(docs, "uag-facts.json", {})

requirements := object.get(object.get(docs, "requirements.json", {}), "requirements", {})

claims := {path: contents | some path, contents in docs; startswith(path, "claims/")}

records := {path: contents | some path, contents in docs; startswith(path, "records/")}

enforcement := object.get(profile, "enforcement", {})

checks := object.get(enforcement, "checks", {})

known_checks := {"static", "secrets", "policy"}

complete := {"complete", "fixed", "passing"}

workflows := {"spec-kit", "gsd-core", "openspec"}

text(value) if {
	is_string(value)
	trim_space(value) != ""
}

problem(code, message) := {"msg": message, "code": code}

format_of(record) := object.get(object.get(record, "results", {}), "format", "")

# A run of the enforcement checks is judged by check_completion.py. It is replaced by the very run that
# evaluates these policies, so its old result must not decide the new one.
judged_here(record) if format_of(record) != "enforcement"

mandatory(name) if object.get(object.get(checks, name, {}), "mandatory", true) == true

# Invalid project profiles

deny_invalid_profile contains problem("E_PROFILE", "uag-profile.json is missing") if not docs["uag-profile.json"]

deny_invalid_profile contains problem("E_PROFILE", "'schema' must be uag-profile/1") if {
	object.get(profile, "schema", "") != "uag-profile/1"
}

deny_invalid_profile contains problem("E_PROFILE", "'specification_workflows' must be a list with at most one known workflow") if {
	not valid_workflows
}

valid_workflows if {
	selected := profile.specification_workflows
	is_array(selected)
	count(selected) <= 1
	every name in selected { name in workflows }
}

deny_invalid_profile contains problem("E_PROFILE", "'superpowers' must be true or false") if {
	not is_boolean(object.get(profile, "superpowers", null))
}

deny_invalid_profile contains problem("E_PROFILE", sprintf("'enforcement.checks' does not say whether '%s' applies", [name])) if {
	some name in known_checks
	not is_boolean(object.get(object.get(checks, name, {}), "mandatory", null))
}

deny_invalid_profile contains problem("E_PROFILE", sprintf("'%s' is not an enforcement check", [name])) if {
	some name, _ in checks
	not name in known_checks
}

deny_invalid_profile contains problem("E_PROFILE", sprintf("'%s' is switched off without a reason", [name])) if {
	some name, check in checks
	object.get(check, "mandatory", null) == false
	not text(object.get(check, "reason", ""))
}

# Missing required security controls

deny_missing_control contains problem("E_CONTROL", sprintf("'%s' is mandatory for every project", [name])) if {
	some name in {"secrets", "policy"}
	not mandatory(name)
}

deny_missing_control contains problem("E_CONTROL", sprintf("the project has %s code, so 'static' is mandatory", [concat(", ", facts.languages)])) if {
	not mandatory("static")
	count(facts.languages) > 0
}

deny_missing_control contains problem("E_CONTROL", "the project is in a Git repository, so 'secrets' must scan its history") if {
	facts.git_repository == true
	object.get(object.get(checks, "secrets", {}), "history", false) != true
}

# Missing mandatory verification evidence

deny_missing_evidence contains problem("E_EVIDENCE", sprintf("%s claims completion without evidence", [path])) if {
	some path, claim in claims
	claim.status in complete
	count(object.get(claim, "evidence", [])) == 0
}

deny_missing_evidence contains problem("E_EVIDENCE", sprintf("%s cites %s, which is not there", [path, ref])) if {
	some path, claim in claims
	some ref in claim.evidence
	not records[ref]
}

deny_missing_evidence contains problem("E_EVIDENCE", sprintf("%s: %v is not an approved requirement", [path, object.get(claim, "requirement", null)])) if {
	some path, claim in claims
	not requirements[object.get(claim, "requirement", "")]
}

deny_missing_evidence contains problem("E_EVIDENCE", sprintf("%s cites no %s record, which %s requires", [path, kind, claim.requirement])) if {
	some path, claim in claims
	claim.status in complete
	some kind in requirements[claim.requirement].required_checks
	cited := {format_of(records[ref]) | some ref in claim.evidence}
	not kind in cited
}

deny_missing_evidence contains problem("E_EVIDENCE", sprintf("there is no result of the mandatory check '%s'", [name])) if {
	some name in {"static", "secrets"}
	mandatory(name)
	not facts.results[name]
}

# Failed required checks

deny_failed_check contains problem("E_FAILED_CHECK", sprintf("%s claims completion, but the command of %s exited %v", [path, ref, records[ref].exit_code])) if {
	some path, claim in claims
	claim.status in complete
	some ref in claim.evidence
	judged_here(records[ref])
	records[ref].exit_code != 0
}

deny_failed_check contains problem("E_FAILED_CHECK", sprintf("the mandatory check '%s' is %s", [name, facts.results[name]])) if {
	some name in {"static", "secrets"}
	mandatory(name)
	not facts.results[name] in {"PASS", "BLOCKED"}
}

# Its own code, because nothing is known to be wrong: the scan could not be done. It is no pass either.
deny_failed_check contains problem("E_BLOCKED_CHECK", sprintf("the mandatory check '%s' is BLOCKED", [name])) if {
	some name in {"static", "secrets"}
	mandatory(name)
	facts.results[name] == "BLOCKED"
}

# Contradictory completion statuses

deny_contradiction contains problem("E_CONTRADICTION", sprintf("%s and %s give %s different statuses", [one, other, claims[one].requirement])) if {
	some one, _ in claims
	some other, _ in claims
	one < other
	claims[one].requirement == claims[other].requirement
	claims[one].status != claims[other].status
}

deny_contradiction contains problem("E_CONTRADICTION", sprintf("%s exited 0, but its tests did not all pass", [path])) if {
	some path, record in records
	record.exit_code == 0
	bad_tests(record)
}

deny_contradiction contains problem("E_CONTRADICTION", sprintf("%s cites %s, which was recorded for %v", [path, ref, records[ref].requirement])) if {
	some path, claim in claims
	some ref in claim.evidence
	records[ref].requirement != claim.requirement
}

deny_contradiction contains problem("E_CONTRADICTION", sprintf("%s claims completion and reports failed or skipped tests", [path])) if {
	some path, claim in claims
	claim.status in complete
	object.get(object.get(claim, "tests", {}), "failed", 0) > 0
}

deny_contradiction contains problem("E_CONTRADICTION", sprintf("%s has the status %v, which is no completion status", [path, object.get(claim, "status", null)])) if {
	some path, claim in claims
	not object.get(claim, "status", "") in complete
}

bad_tests(record) if record.tests.counts.failures + record.tests.counts.errors > 0

bad_tests(record) if record.tests.counts.ran == 0

# Unauthorized verification exceptions

deny_unauthorized_exception contains problem("E_EXCEPTION", sprintf("exception %d is not approved by a listed approver, with a date", [index])) if {
	some index, entry in enforcement.exceptions
	not approved(entry)
}

approved(entry) if {
	entry.approved_by in enforcement.approvers
	regex.match(`^\d{4}-\d{2}-\d{2}$`, entry.approved_on)
}

deny_unauthorized_exception contains problem("E_EXCEPTION", sprintf("exception %d gives no reason", [index])) if {
	some index, entry in enforcement.exceptions
	not text(object.get(entry, "reason", ""))
}

deny_unauthorized_exception contains problem("E_EXCEPTION", sprintf("exception %d is not for one rule in one file", [index])) if {
	some index, entry in enforcement.exceptions
	not narrow(entry)
}

narrow(entry) if {
	every key in {"rule", "file"} {
		text(entry[key])
		not regex.match(`[*?\[\]|]|/$`, entry[key])
	}
}

deny_unauthorized_exception contains problem("E_EXCEPTION", sprintf("%s: the skip of %s has no reason", [id, name])) if {
	some id, spec in requirements
	some name, reason in spec.allowed_skips
	not text(reason)
}

deny_unauthorized_exception contains problem("E_EXCEPTION", sprintf("%s: %s is required and may not be skipped", [id, name])) if {
	some id, spec in requirements
	some name, _ in spec.allowed_skips
	name in spec.required_tests
}

deny_unauthorized_exception contains problem("E_EXCEPTION", sprintf("testing.%s: a left-out or reviewed result has no reason", [section])) if {
	some section, policy in object.get(profile, "testing", {})
	some key in {"excluded", "reviewed"}
	some entry in policy[key]
	not text(object.get(entry, "reason", ""))
}
