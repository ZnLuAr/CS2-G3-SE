# Project Standards

This document sets out how to write, how to check and when work counts as complete. For a Git tutorial, see the [README](../../README.en.md#team-collaboration-guidelines).

## Documentation and Explanation Requirements

Documents, comments and collaboration instructions should state the necessary prerequisites, concrete steps and expected results so they can be consulted by task; they should not judge a member's experience or skill level.

- Prefer Chinese for explanations and comments; keep file names, class names, parameters and commands in accurate English, with the Chinese meaning on first appearance. For example, `MemberService` is the "member business service"; do not just write "call the service".
- When writing operating instructions, state: what is needed beforehand, which directory to work in, what the steps are, what can be seen on success, and how to troubleshoot failures. Explain how to replace placeholders.
- First explain the purpose with a concrete example, then introduce terminology. Do not treat "set up the environment", "add some tests" or "implement it according to the architecture" as complete instructions.
- In operating instructions, distinguish verified, executable commands from planned commands; clearly mark planned commands and files that do not yet exist. Write verification results into the development records, not into reader-facing documents; tests that have not been run must not be written up as passing.
- A method description should state the input, the return result, possible errors and the data that will be modified; explain special rules in Chinese, and do not require a comment on every line of simple code.
- Keep reading and task steps in the unified [documentation index](README.md#start-here), so that each document does not describe its own different process.

## Code Conventions

- Use `snake_case` for files, functions and variables, `PascalCase` for classes and `UPPER_SNAKE_CASE` for constants, in the PEP-8 style.
- Use UTF-8 and 4-space indentation; add type annotations for parameters and return values to public methods.
- Before implementing the backend, align with the [backend public interface conventions](architecture/backend.md#4-common-interface-contracts), Python types and SQL fields; before implementing the frontend, align with the [frontend API usage conventions](architecture/frontend.md#4-api-calling-conventions). Business lists always return `Page[T]` (for an empty result, items is an empty list), details return the corresponding View, and failures raise exceptions; a single function must not switch between a dictionary, a list and None.
- An interface change must modify the type definitions, implementation, callers, documentation and related tests at the same time, and have the integrating group member review it. Query tests cover zero, one and multiple records, a missing record and no permission, checking the return structure and exception types.
- A function should ideally do only one thing; state the reason for complex rules, and avoid comments that merely restate the code.
- The command-line interface (CLI) and the Web API handle input and output; the use-case layer (Logic) orchestrates business, manages sessions and transactions; domain services (Service) validate permissions, data scope and business rules; the data access layer (DB) handles database reads and writes.
- Browser applications live under `frontend/`; the backend HTTP adapter layer is in `src/web/`. HTTP business identifiers use positive decimal strings without leading zeros, in the range 1 to 2^63-1; counts and pagination use numbers. Python business identifiers use `int`, and SQL uses `BIGINT`.
- Inside the CLI, separate the interaction loop, menus, operation handlers, input and formatting; operation handlers are split by business module. Input format checks and service-layer business validation each have their own responsibility; see the [backend architecture](architecture/backend.md) for the backend structure and the [frontend architecture](architecture/frontend.md) for the web structure.
- Reuse existing configuration, logging, database and validation methods; explain the purpose before adding a new dependency.
- Read database addresses, passwords and similar settings from the environment configuration; do not commit `.env`, real data, logs or virtual environments.

## Configuration, Exceptions and Logging

- Configure deployment parameters centrally; define business thresholds only once; keep module-private constants in the file that uses them. Business data such as card prices goes in the database.
- Give clear Chinese prompts for invalid input, insufficient balance, a full booking and similar cases; do not swallow errors with `except: pass`.
- Define business exceptions centrally in `src/errors/`; the Service raises domain exceptions, the Logic rolls back and releases the session, and the unified error handling entry point generates the prompt and records a redacted log, which the CLI or Web API outputs. For the contract, see [backend error handling](architecture/backend.md#10-error-handling) and the [logging system](architecture/backend.md#11-logging-system).
- Logs record the operation, time, related record IDs and failure reason, and do not record passwords, full contact details or body measurement details.
- Use parameterised statements for database queries; use `Decimal` / `DECIMAL` for amounts to avoid floating-point errors.
- Maintain Python dependencies by scenario in `requirements/core.txt`, `web.txt` and `dev.txt`, with all runtime dependencies collected in `all.txt`. Maintain frontend dependencies and locked versions in `frontend/package.json` and `package-lock.json` respectively.

## Quality Requirements

- The CLI can complete the main flow on its own: member registration → selling a gym card or personal training package → booking or entry → check-in and session consumption → review → viewing reports.
- The default start-up must not depend on a TUI library; `--tui` only outputs a prompt and exits with code 1, and the terminal interface is not implemented; once implemented, verify that it uses the same business rules as the command-line entry point.
- The default CLI and the Web API start periodic background tasks (Worker); on exit they first wait for the current tasks to finish, then release database resources. On shutdown timeout, dependencies still in use must be retained for later reclamation.
- Invalid input, empty lists, missing records and repeated operations do not make the program crash for no reason.
- A sales order, payment collection, entitlement creation and gift card should complete in the same database transaction; booking and package allowance reservation, and session consumption and package deduction, should each also complete in the same transaction, and a failure must not leave only half of the change applied.
- Check permissions in the service layer: members can only operate on their own data, and coaches can only manage the courses they are responsible for; do not rely on hiding menus alone.
- For new business and bug fixes, verify the normal, boundary and failure cases; use a real MySQL to check rollback, repeated requests and concurrent conflicts for key transactions.
- Tests check the final result, such as the balance, booking state and database records, not just that "some function was called".

## Collaboration and Definition of Done

1. Before starting, look up the features you are responsible for in the [feature list](../feature-list.csv) and confirm the interfaces of the related modules; for entries owned jointly, first clarify which methods each person is responsible for.
2. Develop on `dev` or your own feature branch in daily work; changes that cross modules or affect the database structure or important business rules must be reviewed by another group member through a PR.
3. After finishing, run the relevant tests and update the documentation and CSV. A mere entry point or empty class does not count as a completed feature.
4. "Done" means the feature is usable, the acceptance points are met and the relevant tests pass; leave the implementation or PR and a test description in the development notes.
5. Record design decisions, problems encountered and group meeting conclusions as you go in the existing [report material directory](../dev-materials-for-report), and do not write up fabricated processes after the fact.

Organise each round of changes into 1 to 3 atomic commits, each around a single purpose, updating its implementation, callers, contract and tests together. Before committing, run a code audit, check the documentation and feature list, and inspect the staged diff. To merge into `dev`, submit a PR from a feature branch and have it reviewed by a group member; when a change is too large, try Stack PRs according to dependencies. For the complete collaboration steps, see [AGENTS.md](../../AGENTS.md#工作流程).

Documents maintain the currently adopted approach; implementation status is maintained in the feature list, and acceptance evidence (the commands actually run, the environment and the results) is recorded in the development records. Rules not yet decided are marked "to be confirmed", and features with only an interface declaration are marked "placeholder". The current architecture has been confirmed by the project initiator, and work proceeds within the confirmed scope; implementation status and architecture confirmation are maintained separately.

## Reference

Follow the naming, layering, feature list and process record approach of the previous semester's `CS2-G10-OOP`.
