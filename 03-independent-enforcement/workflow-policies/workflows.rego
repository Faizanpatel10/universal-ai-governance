# What a GitHub Actions workflow of this project may contain, evaluated by Conftest on the parsed YAML.
#
# scripts/ci.py passes every file of .github/workflows. With --combine, input is a list of {path, contents}.
# The rules refuse what they do not know: another runner, another permission, an expression in a script.
package main

import rego.v1

runners := {"ubuntu-24.04"}

# The only write permission, and the only file and trigger it is for: a workflow that GitHub takes from the
# default branch and that runs no code of the candidate.
verdict_workflow := "governance-verdict.yml"

problem(code, message) := {"msg": message, "code": code}

workflow contains [name, doc.contents] if {
	some doc in input
	parts := split(doc.path, "/")
	name := parts[count(parts) - 1]
}

# YAML 1.1 reads the key "on" as true.
triggers(contents) := object.get(contents, "on", object.get(contents, "true", {}))

triggered_by(contents, event) if triggers(contents) == event

triggered_by(contents, event) if event in triggers(contents)

triggered_by(contents, event) if is_object(triggers(contents)[event])

triggered_by(contents, event) if {
	is_object(triggers(contents))
	event in object.keys(triggers(contents))
}

job contains [name, id, body] if {
	some [name, contents] in workflow
	some id, body in contents.jobs
}

step contains [name, id, body] if {
	some [name, id, content] in job
	some body in content.steps
}

deny_malformed contains problem("E_WORKFLOW", sprintf("%s has no jobs", [name])) if {
	some [name, contents] in workflow
	not is_object(object.get(contents, "jobs", null))
}

deny_trigger contains problem("E_WORKFLOW_TRIGGER", sprintf("%s: %s runs with privileges on behalf of untrusted code", [name, event])) if {
	some [name, contents] in workflow
	some event in {"pull_request_target", "issue_comment", "issues", "discussion", "discussion_comment", "repository_dispatch"}
	triggered_by(contents, event)
}

deny_trigger contains problem("E_WORKFLOW_TRIGGER", sprintf("%s: only %s may use workflow_run", [name, verdict_workflow])) if {
	some [name, contents] in workflow
	triggered_by(contents, "workflow_run")
	name != verdict_workflow
}

deny_permission contains problem("E_WORKFLOW_PERMISSION", sprintf("%s: the workflow must set 'permissions' to a list of scopes", [name])) if {
	some [name, contents] in workflow
	not is_object(object.get(contents, "permissions", null))
}

deny_permission contains problem("E_WORKFLOW_PERMISSION", sprintf("%s: job %s must list its scopes", [name, id])) if {
	some [name, id, body] in job
	not is_object(object.get(body, "permissions", {}))
}

granted contains [name, scope, value] if {
	some [name, contents] in workflow
	some scope, value in contents.permissions
}

granted contains [name, scope, value] if {
	some [name, _, body] in job
	some scope, value in body.permissions
}

deny_permission contains problem("E_WORKFLOW_PERMISSION", sprintf("%s: %s: %v is not allowed", [name, scope, value])) if {
	some [name, scope, value] in granted
	not value in {"read", "none"}
	not status_of_the_verdict(name, scope, value)
}

status_of_the_verdict(name, scope, value) if {
	name == verdict_workflow
	scope == "statuses"
	value == "write"
}

used contains [name, reference] if {
	some [name, _, body] in step
	reference := body.uses
}

used contains [name, reference] if {
	some [name, _, body] in job
	reference := body.uses
}

deny_unpinned contains problem("E_WORKFLOW_UNPINNED", sprintf("%s: %s is not pinned to a commit", [name, reference])) if {
	some [name, reference] in used
	not startswith(reference, "./.github/workflows/")
	not regex.match(`^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$`, reference)
}

deny_runner contains problem("E_WORKFLOW_RUNNER", sprintf("%s: job %s must run on %s", [name, id, concat(", ", runners)])) if {
	some [name, id, body] in job
	not body.uses
	not body["runs-on"] in runners
}

deny_container contains problem("E_WORKFLOW_CONTAINER", sprintf("%s: job %s: containers and services are not allowed", [name, id])) if {
	some [name, id, body] in job
	some key in {"container", "services"}
	body[key]
}

deny_timeout contains problem("E_WORKFLOW_TIMEOUT", sprintf("%s: job %s needs 'timeout-minutes' of at most 60", [name, id])) if {
	some [name, id, body] in job
	not body.uses
	not limited(object.get(body, "timeout-minutes", 0))
}

limited(value) if {
	is_number(value)
	value > 0
	value <= 60
}

# The reusable workflow takes the number of minutes from its caller's list of checks.
limited(value) if value == "${{ matrix.timeout }}"

deny_expression contains problem("E_WORKFLOW_EXPRESSION", sprintf("%s: job %s: an expression inside a script; pass it through 'env'", [name, id])) if {
	some [name, id, body] in step
	contains(body.run, "${{")
}

deny_script contains problem("E_WORKFLOW_SCRIPT", sprintf("%s: job %s: %s is not allowed in a script", [name, id, word])) if {
	some [name, id, body] in step
	some word in {"--privileged", "docker.sock", "curl | sh", "GITHUB_ENV", "GITHUB_PATH"}
	contains(body.run, word)
}

deny_secret contains problem("E_WORKFLOW_SECRET", sprintf("%s uses a secret", [name])) if {
	some [name, contents] in workflow
	walk(contents, [_, value])
	is_string(value)
	regex.match(`(?i)\bsecrets\s*[.\[]|^inherit$|toJSON\(\s*secrets`, value)
}

deny_tolerance contains problem("E_WORKFLOW_TOLERANCE", sprintf("%s: job %s: 'continue-on-error' hides a failure", [name, id])) if {
	some [name, id, body] in job
	walk(body, [path, _])
	path[count(path) - 1] == "continue-on-error"
}

deny_checkout contains problem("E_WORKFLOW_CHECKOUT", sprintf("%s: job %s: checkout must set persist-credentials to false", [name, id])) if {
	some [name, id, body] in step
	startswith(body.uses, "actions/checkout@")
	object.get(object.get(body, "with", {}), "persist-credentials", true) != false
}

deny_checkout contains problem("E_WORKFLOW_CHECKOUT", sprintf("%s: job %s: a workflow with write permission must not fetch the candidate", [name, id])) if {
	some [name, id, body] in step
	name == verdict_workflow
	startswith(body.uses, "actions/checkout@")
	object.get(object.get(body, "with", {}), "ref", null) != null
}

deny_checkout contains problem("E_WORKFLOW_CHECKOUT", sprintf("%s: job %s: only the default branch may be checked out here", [name, id])) if {
	some [name, id, body] in step
	name == verdict_workflow
	startswith(body.uses, "actions/checkout@")
	object.get(object.get(body, "with", {}), "repository", null) != null
}

deny_concurrency contains problem("E_WORKFLOW_CANCELLATION", sprintf("%s: a workflow for pull requests must say in 'concurrency' what a newer commit does to an older run", [name])) if {
	some [name, contents] in workflow
	triggered_by(contents, "pull_request")
	not is_object(object.get(contents, "concurrency", null))
}
