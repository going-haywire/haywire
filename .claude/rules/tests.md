---
paths:
  - "tests/**"
  - "**/test_*.py"
  - "**/conftest.py"
---

# Tests

Before writing, changing or deleting a test, read
[Coding standards, *V · Tests*](../../docs/reference/coding-standards.md#v-tests). Its rules:

- CS-V1 · A test is kept or deleted for what it protects, not for how its assertion looks
- CS-V2 · A test goes through a seam
- CS-V3 · A double stands only at the edge of the process
- CS-V4 · One behaviour per test, and one case per path and per boundary
- CS-V5 · A test doesn't test Python, pydantic or NiceGUI
- CS-V6 · A test never pins wording
- CS-V7 · A test says why when its assertion doesn't
- CS-V8 · A test runs in the cheapest tier that can see the behaviour
- CS-V9 · A test can fail
- CS-V10 · An expected value comes from outside the code

Running tests, tiers, fixtures and waiting: [tests/README.md](../../tests/README.md).
