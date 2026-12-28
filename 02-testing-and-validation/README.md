# Group 02: Testing and validation

Tools that show whether software behaves as required, and whether the tests would notice if it did not. TEST-07 to TEST-10 are integrated in Phase 2A; the rest is Phase 2B, not authorized.

**Status:** TEST-07 to TEST-10 are `INTEGRATED`; see [`integrations/`](integrations/README.md). None has the final verified status, which is a separate owner decision. TEST-11 to TEST-13 are `INVENTORIED`: listed and identified only. The `../governance/upstream-registry.json` file is the source of truth for status and risk notes, and Phase 0 verification fails if this table differs from it.

| ID | Upstream | Intended capability | License | Status |
|---|---|---|---|---|
| TEST-07 | [Stryker.NET](https://github.com/stryker-mutator/stryker-net) | Mutation testing for .NET | Apache-2.0 | INTEGRATED |
| TEST-08 | [Mutmut](https://github.com/boxed/mutmut) | Mutation testing for Python | BSD-3-Clause | INTEGRATED |
| TEST-09 | [StrykerJS](https://github.com/stryker-mutator/stryker-js) | Mutation testing for JavaScript and TypeScript | Apache-2.0 | INTEGRATED |
| TEST-10 | [Hypothesis](https://github.com/HypothesisWorks/hypothesis) | Property-based testing, edge-case discovery, invariant validation | MPL-2.0 | INTEGRATED |
| TEST-11 | [Playwright](https://github.com/microsoft/playwright) | Browser-based functional and end-to-end testing | Apache-2.0 | INVENTORIED |
| TEST-12 | [Testcontainers for .NET](https://github.com/testcontainers/testcontainers-dotnet) | Integration testing against real containerized services | MIT | INVENTORIED |
| TEST-13 | [Schemathesis](https://github.com/schemathesis/schemathesis) | API contract testing and schema-generated API test cases | MIT | INVENTORIED |

## Selection rule

Choose by the target project's language and architecture. No project needs all seven. For TEST-07 to TEST-10, `scripts/test_integrity.py profile` rejects a tool that does not fit the declared language.

| If the project has | Consider |
|---|---|
| .NET code | TEST-07 for mutation testing, TEST-12 for real-service integration tests |
| Python code | TEST-08 for mutation testing, TEST-10 for property-based testing |
| JavaScript or TypeScript code | TEST-09 for mutation testing |
| A browser user interface | TEST-11 |
| An HTTP API with a machine-readable schema | TEST-13 |

Testcontainers libraries for other languages may be added later as optional extensions. They are not part of the 21-entry inventory.
