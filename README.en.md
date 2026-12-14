# JC2001 Software Engineering Group Project — Group 3

## Introduction to Software Engineering · Group Project

---

## Project Overview

This repository is for the group project of the **JC2001 Introduction to Software Engineering** course: a software product development project.

**Project theme: gym management system.** It serves members, coaches, the front desk and administrators. The system sells gym cards and personal training packages separately; when purchasing a designated package, a gym card for a set period may be granted according to the product rules. Bookings consume package allowance, and entry is possible with a valid gym card or a valid personal training booking for the day of the class. The core flow is "member registration → entitlement sale → booking or entry → check-in and session consumption → review and reports", and the system also provides equipment management and body measurement records.

### 📚 Documentation Guide

Course materials, system design and process records are collected under [`docs/`](docs), with a complete index in [`docs/README.md`](docs/en/README.md). Git collaboration instructions and a brief technology stack stay in this README.

Quick guide, to be read in order:

| If you want to… | Go to |
|--------|--------|
| See the reading order and participation steps | [Participation guide in `docs/README.md`](docs/en/README.md#start-here) (reading order, task allocation, development and acceptance examples) |
| Learn the assignment requirements and deadlines | [`docs/project-introduction.md`](docs/en/project-introduction.md) (Chinese translation of the Practical 1 handout) |
| See the design of your module and how it connects to other modules | [System Architecture Overview](docs/en/architecture.md), [Backend Architecture](docs/en/architecture/backend.md), [Frontend Architecture](docs/en/architecture/frontend.md) |
| See the coding standards and quality requirements | [`docs/project-standards.md`](docs/en/project-standards.md) |
| **Record the development process (to gather material for the report)** | [`docs/dev-materials-for-report/`](docs/dev-materials-for-report), choose one of four: design decisions / development log / testing notes / meeting notes |
| Learn how to collaborate with Git / PRs | [Team Collaboration Guidelines](#team-collaboration-guidelines) in this README |
| See feature details and ownership | [`docs/feature-list.csv`](docs/feature-list.csv) |
| Learn the technology stack | [Technology Stack](#technology-stack) later in this README (Python, MySQL, FastAPI and Vue, command-line interface by default) |
| Build the Windows executable, or see what is in the release package and how to use it | [`docs/packaging.md`](docs/en/packaging.md) (local builds, the release build workflow, usage of the executable and the image archive) |

> ⚠️ **Report material (decision records, development log, testing notes, meeting notes) should be written as you develop** and should not be left to be recalled at the deadline. The course grade looks at the **process** — the more material you gather as you go, the more the final report has to say.

---

### Key Course Dates (2026)

| Item | Deadline |
|------|----------|
| Group formation (self-group enrolment on MyAberdeen) | 2026-09-14 23:59 CST |
| Submit the Project Proposal | 2026-09-25 23:59 CST |
| Project updates / technical report / PoC software / presentation | See the MyAberdeen course page |

## Group Members (in no particular order)

Division of work:

| Name | Responsibility | GitHub ID |
|------|----------|-----------|
| MINGJIN LI | Body measurement, payment collection, reports | [Matthew-0223](https://github.com/Matthew-0223) |
| XINGZHOU PENG | Members, membership cards | [xing-520](https://github.com/xing-520) |
| YIHAO QIAN | Check-in, reviews | [QYH662](https://github.com/QYH662) |
| TUAO SONG | Equipment, body measurement | [stastasta777](https://github.com/stastasta777) |
| JIAFENG YE | Accounts and permissions, exceptions and logging | [Kelvinvoyage](https://github.com/Kelvinvoyage) |
| WEIJIE ZHOU | Coaches, courses, bookings | [Q123422](https://github.com/Q123422) |
| YUXI ZHU | Courses, bookings | [shaun070119](https://github.com/shaun070119) |
| Guanyu ZHOU | Documentation and report writing | [JOJOgy](https://github.com/JOJOgy) |
| Lvzhen ZHOU | Browser frontend, overall testing and the remaining parts | [ZnLuAr](https://github.com/ZnLuAr) |

## Repository Structure

Below are the main files; each package's `__init__.py` and similar business files are omitted. See the [System Architecture Overview](docs/en/architecture.md) for layer responsibilities.

```
.
├── main.py                         # Program entry point: parses arguments and starts
├── config.json.example             # Configuration template: database, logging, time zone and Web
├── config.test.json.example        # Configuration template for MySQL integration tests
├── pytest.ini                      # pytest configuration: test directories and the mysql marker
├── Dockerfile                      # Backend runtime image, shared by the CLI and the Web API
├── compose.yml                     # Container orchestration: database, backend API and frontend site
├── deploy/                         # Container deployment: start-up bootstrap bootstrap.py and entry script entrypoint.sh
├── src/                            # Application code package
│   ├── app.py                      # Application lifecycle and resource assembly
│   ├── config.py                   # Configuration reading: database, logging, time zone and Web
│   ├── cmd/                        # Database, test and local log commands
│   │   ├── db.py                   # init: create tables; check: verify required tables and version; seed: demo data
│   │   ├── logs.py                 # Browse log snapshots using the local configuration
│   │   └── test.py                 # unit/mysql/all: unified test entry point
│   ├── security/                   # Password format validation, hashing and verification
│   ├── logging/                    # Logging lifecycle, event and snapshot contracts
│   │   ├── lifecycle.py            # Configuration and shutdown
│   │   ├── events.py               # Fixed operation names, results and redacted events
│   │   └── snapshots.py            # Fixed snapshot reading and querying
│   ├── errors/                     # Exception definitions and unified handling
│   ├── models/                     # Data models and type definitions
│   │   └── contracts.py            # Common types: Input, View, Page
│   ├── logic/                      # Use-case layer: cross-service orchestration, Session and transactions
│   ├── services/                   # Domain services: permissions, data scope and business rules
│   │   ├── auth_service.py         # Accounts and permissions
│   │   ├── member_service.py       # Member profiles
│   │   ├── notification_service.py # In-site notifications
│   │   ├── waitlist_service.py     # Waitlist queue
│   │   ├── recommendation_service.py # Course recommendations
│   │   └── ...                     # Other business services
│   ├── db/                         # Repositories and database runtime tools
│   │   ├── connection.py           # Connection pool management
│   │   ├── *_repo.py               # Data access objects (DAO) for each module
│   │   └── ...
│   ├── ui/                         # User interface layer
│   │   ├── cli/                    # Command-line interface (default)
│   │   │   ├── app.py              # CLI main loop
│   │   │   ├── menus.py            # Menu definitions
│   │   │   ├── prompts.py          # Input collection
│   │   │   ├── formatters.py       # Result display
│   │   │   └── handlers/           # Business interaction handlers
│   │   └── tui/                    # Placeholder entry contract for the terminal interface (not implemented)
│   │       └── app.py              # Placeholder declaration of the terminal interface entry method
│   ├── web/                        # FastAPI HTTP adapter (routes, request and response models, authentication)
│   └── tasks/                      # Single-thread periodic scheduling and shutdown coordination
├── frontend/                       # Vue and TypeScript browser frontend and frontend tests
├── tests/                          # Backend tests
│   ├── contracts/                  # Consistency between architecture and source declarations
│   ├── unit/                       # Unit tests for configuration, interaction and resources
│   ├── api/                        # HTTP adapter tests using Logic doubles
│   ├── integration/                # Standalone MySQL integration tests
│   └── support/                    # Shared CLI and MySQL fixtures
├── sql/                            # Database initial structure scripts
│   └── 001_initial_schema.sql      # v4 initial structure
├── requirements/                   # Python dependencies grouped by run scenario
│   ├── core.txt                    # Default CLI and database dependencies
│   ├── web.txt                     # Web API runtime dependencies
│   ├── dev.txt                     # Development and test tools
│   └── all.txt                     # All runtime dependencies, excluding test tools
├── examples/                       # Runnable examples: README.md and the equipment/body measurement statistics statistics_demo.py
├── packaging/                      # Build scripts for the Windows executable
├── docs/                           # Documentation directory
│   ├── README.md                   # Documentation index
│   ├── architecture.md             # System architecture overview
│   ├── architecture/backend.md     # Backend architecture and interface contracts
│   ├── architecture/frontend.md    # Frontend architecture and interaction contracts
│   ├── deployment.md               # Container deployment (Docker Compose)
│   ├── project-standards.md        # Code and documentation standards
│   ├── project-introduction.md     # Chinese translation of the course practical handout
│   ├── pr-workflow-examples.md     # PR workflow examples
│   ├── feature-list.csv            # Feature list and implementation status
│   └── dev-materials-for-report/   # Report material (development log, decision records, etc.)
├── LICENSE                         # Full MIT licence text
├── .env.example                    # Environment variable template for container deployment
├── .gitignore
├── AGENTS.md                       # Agent collaboration conventions
└── README.md                       # This file
```

> Shared data types are in [contracts.py](src/models/contracts.py); the [member profile service](src/services/member_service.py) shows the style of public method signatures and Chinese explanations. Test categories and run steps for the backend are in [tests/README.md](tests/README.en.md), and the browser application and its tests are in [frontend/README.md](frontend/README.en.md).
>
> The business for the four identities — member, coach, front desk and administrator — is wired into the three backend layers around "buy product → book personal training → check in → consume session → review"; there are also equipment management, body measurement records, gym entry, waitlists, gift-card rules, notifications, operation logs and business reports. Products and sales (including membership card and package entitlements, gift-card rules, order queries and gym entry), account maintenance and operation log queries, bookings, check-in and session consumption, course reviews, member profiles, courses and scheduling, equipment, body measurement, notifications, recommendations and reports provide command-line entry points; the browser side in `frontend/` is a Vue single-page application offering login, member, coach, front desk and administrator pages together with the frontend test entry point. See the [feature list](docs/feature-list.csv) for the number, owner and acceptance requirements of each feature.
>
> The architecture entry point is `docs/architecture.md`; detailed contracts are in the backend and frontend chapters. `--help` and `python -m src.cmd.test` do not connect to MySQL.
>
> Both the default CLI and the Web API start periodic tasks for waitlist reconciliation and recommendation refresh; when the application shuts down it first waits for the tasks to exit, then releases the database connection pool. Waitlist reconciliation runs once every 300 seconds, and recommendation refresh checks every 30 seconds whether there is a new refresh request.
>
> Help and default test commands (first prepare dependencies as described in the [installation steps](docs/en/README.md#installation-and-test-commands), and run them from the repository root):
>
> ```bash
> python main.py --help
> python -m src.cmd.test
> ```
>
> The MySQL integration test cases for the database commands `init` (create the v4 table structure), `check` (verify the required tables and structure version) and `seed` (interactively enter the four demo passwords) are in `tests/integration/test_database_init.py`; the password input in the test cases is supplied by the tests.
>
> When running from source, first create an empty database, put the connection details into your local `config.json`, then follow the steps in [Installation and Test Commands](docs/en/README.md#installation-and-test-commands); the commands, expected output and handling of common failures are all written in that section. For deploying MySQL, the backend API and the frontend site all at once with Docker Compose, see [Container Deployment](docs/en/deployment.md). Preparation and cleanup rules for the dedicated test database are in the [backend test guide](tests/README.en.md#mysql-integration-tests).
>
> For document organisation, collaboration steps and technical contracts, see the project's participation guide, project standards and architecture chapters.

---

## Team Collaboration Guidelines

> The following covers the daily development flow, commit conventions and PR review. The commands below are run from the repository root (the directory where this README and `docs/` are visible). `<file name>` and `<feature name>` are placeholders; replace them with actual names at execution time and drop the angle brackets.

### Core Principles

**Important: do not change code directly on the `main` branch.**

The `main` branch is the stable version and only accepts verified code. All development happens on feature branches, which are merged into `dev` through pull requests.

---

### Branch Management

| Branch | Purpose | Who can commit directly |
|------|------|----------------|
| `main` | Stable version, used for milestone submissions | Updated only by merging `dev` |
| `dev` | Development integration branch | Merged only through PRs |
| `feat/<feature name>` | Feature development branch | Its creator, merged into `dev` through a PR |
| `fix/<problem description>` | Bug fix branch | Its creator, merged into `dev` through a PR |

---

### Standard Workflow

This is the unified flow for all development tasks, covering the complete steps from cloning the repository to merging a feature.

#### First Use: Clone the Repository

```bash
# 1. Clone the repository locally
git clone git@github.com:ZnLuAr/CS2-G3-SE.git
cd CS2-G3-SE

# 2. Switch to the dev branch
git checkout dev

# 3. Confirm the current branch
git branch
# You should see * dev (the asterisk marks the current branch)

# 4. Copy the configuration file template
cp config.json.example config.json
# Then edit config.json and fill in the actual database configuration
# Note: config.json is already in .gitignore and will not be committed
```

#### 1. Start a New Task

```bash
# Make sure dev is up to date
git checkout dev
git pull origin dev

# Create a feature branch (choose the prefix according to the task type)
git checkout -b feat/member-crud        # New feature
# Or
git checkout -b fix/booking-conflict    # Bug fix

# Confirm you are on the new branch
git branch
# You should see * feat/member-crud
```

#### 2. Develop and Commit

```bash
# Develop the code...

# Review the changes
git status
git diff

# Self-check before committing
# (If using Agents, you can have the AI follow .agents/skills/code-review/SKILL.md):
# - Business logic: return types, exceptions, transactions, business rules
# - Security: input validation, SQL injection, password handling
# - Code quality: naming, responsibilities, complexity, error handling
# - Documentation sync: corresponding architecture chapter, participation instructions and feature list

# Stage and commit
git add <file name>
git commit -m "feat(member): implement member registration"
```

#### 3. Push and Create a Pull Request

```bash
# Push to the remote (the first push creates the remote branch)
git push origin feat/member-crud

# Visiting the GitHub repository page shows a "Compare & pull request" prompt
# Or visit directly: https://github.com/ZnLuAr/CS2-G3-SE/pulls

# Create the PR:
# - Base: dev
# - Compare: feat/member-crud
# - Fill in the title and description (see "PR Titles and Descriptions" below)
```

#### 4. Respond to Review Comments

```bash
# If the reviewer suggests changes:

# Modify the code locally and commit
git add <file name>
git commit -m "fix: revise the validation logic according to the review comments"

# Push the update (the PR updates automatically)
git push origin feat/member-crud
```

#### 5. Clean Up After Merging

```bash
# After the PR is merged, switch back to dev and delete the (optional) local branch
git checkout dev
git pull origin dev
git branch -d feat/member-crud
```

---

### Common Commands for Checking Project Status

```bash
git status              # See which files have been modified
git log --oneline       # View the commit history (concise)
git diff                # See exactly what was changed
git branch              # View all branches; * marks the current branch
```

---

### Commit Message Format

Just state clearly what was done; the suggested format is:

```
<type>: <short description>
```

Common types:

| Type | Meaning |
|------|------|
| `feat` | New feature |
| `fix` | Bug fix |
| `docs` | Documentation update |
| `test` | Add or modify tests |
| `refactor` | Refactoring (without changing behaviour) |
| `chore` | Miscellaneous (dependency updates, configuration changes, etc.) |

Examples:
- `feat: add user login`
- `fix: fix the encoding error on form submission`
- `docs: update the member information in the README`

---

### PR Titles and Descriptions

Use the commit format for the title: `<type>(<scope>): <short description>`, for example `feat(member): add member registration and lookup`.

The description is best written in the following structure (ready to copy):

```markdown
## Overview

What this PR does and why (one or two sentences).

## Changes

- List what changed by file / module
- Key design points and changes to external interfaces (if any)

## Self-check Checklist

- [ ] Code audit has been run (see `.agents/skills/code-review/SKILL.md`)
- [ ] The relevant tests have been run (or explain why there are no tests)
- [ ] The documentation matches the actual code (update the documentation when behaviour changes)
```

**For complete PR examples and a review guide**, see [`docs/pr-workflow-examples.md`](docs/en/pr-workflow-examples.md).

---

### Common Problems and Solutions

<details>
<summary><b>Git push reports "rejected" or "non-fast-forward"</b></summary>

This means the remote repository has new commits and your local code is not up to date.

**Solution:**
```bash
# Taking the current feature branch feat/member-crud as an example, first fetch the remote updates
git fetch origin
git merge origin/feat/member-crud

# If there are conflicts, Git reports which files conflict
# Open the conflicted files and find the <<<<<<< and >>>>>>> markers
# Manually keep the correct code and delete the conflict markers

# After resolving the conflicts, commit again
git add <conflicting file>
git commit -m "fix: resolve the merge conflict"
git push origin feat/member-crud
```

After a successful merge, re-run the relevant checks and push the current feature branch; the PR updates automatically. If the remote branch is reported as missing, first use `git branch -vv` to confirm the branch and its tracking relationship; if the meaning of a conflict is unclear, check it together with the group member responsible for that module.
</details>

<details>
<summary><b>What if I accidentally changed code on the main branch?</b></summary>

**Not committed yet:**
```bash
# Switch to the dev branch; Git carries your changes over with you
git checkout dev
```

**Committed but not pushed yet:** first keep a branch for the current version so the commits are preserved:
```bash
# The branch name can be changed to one that is not yet in use
git switch -c rescue/main-work
```

This does not delete the commits. Send the output of `git status` and `git log -3 --oneline` to the collaborating members, check it together and move the needed commits to `dev`; do not copy commands that reset or force-roll-back directly.

**Already pushed:**
First check the remote branch and commit history with the collaborating members, then handle it together.
</details>

<details>
<summary><b>I want to undo recent changes</b></summary>

First use `git diff` to see exactly what changed. The following "discard changes" operations remove uncommitted content; run them only when you are sure you do not need to keep it. If unsure, back up the file by copying it first, or look at it together with a group member.

**Not staged yet, and want to discard the changes to one file:**
```bash
git restore <file name>       # Restore the file, discarding its uncommitted changes
```

**Already staged, and only want to remove it from the commit while keeping the content:**
```bash
git restore --staged <file name>  # Unstage the file; the changes in the file remain
```

**Committed but not pushed yet, and want to redo the last commit:**
```bash
git reset --soft HEAD~1     # Undo the last commit record; the changes remain staged
```

This command is only for your own last commit that has not been pushed yet. If it has already been pushed or you are unsure of the current state, ask a group member for help first.
</details>

---

### File Management

- **Do not commit** virtual environment directories (`venv/`, `__pycache__/`, etc., already configured in `.gitignore`).
- **Do not commit** IDE configurations (`.idea/`, `.vscode/`).
- **Do not commit** data files and logs generated at runtime (`data/`, `*.log`).
- **Do not commit** environment variable / secret files (`.env`, strictly forbidden in the repository).
- **Do not commit** ~~your little secrets~~.
- Before changing files, make sure you are working on top of the latest code.

### Notes

- If you need to change a module owned by someone else, **communicate in advance**.
- When you hit a merge conflict or are unsure about an operation, ask in the group chat to avoid overwriting others' work.
- If you really cannot think of one or cannot be bothered to write a commit message, take a look at https://github.com/AptS-1547/gcop-rs

---

## Technology Stack

The technology stack is **Python 3.10+ + MySQL 8.4**. The default is a text-menu CLI; the terminal interface is not implemented, and passing `--tui` only outputs the message "TUI 尚未就绪" and exits with code 1.

Database access uses SQLAlchemy 2 + PyMySQL, password hashing uses argon2-cffi, and on Windows `tzdata` is installed to provide time zone data. Dependencies are grouped by run scenario under `requirements/`: `core.txt` holds the minimal runtime dependencies of the default CLI, `web.txt` adds the Web API on top of the core dependencies, `all.txt` collects all runtime dependencies, and `dev.txt` holds test tools. Logging uses the logging module agreed by the project. Git / GitHub is used for team collaboration.

The Web API uses FastAPI, Pydantic 2, Uvicorn and PyJWT. The browser application is in `frontend/` and uses Vue 3, TypeScript, Vite, Vue Router, Pinia, TanStack Query and Axios; Vitest and Playwright handle unit tests and browser tests respectively. Installation and start-up steps are in the [participation guide](docs/en/README.md).

The CLI connects to MySQL from a trusted teaching terminal; the web frontend accesses business functionality through the API provided by the server, and database credentials are kept by the backend. Both entry points share the Logic use cases. See the [System Architecture Overview](docs/en/architecture.md) and its backend and frontend chapters for the layers and usage.

---

## Licence

The project uses the MIT Licence: anyone may obtain the software and its copies free of charge, and use, copy, modify, merge, publish, distribute, sublicense and sell it, provided that the copyright notice and permission notice are retained in all copies or substantial portions; the software is provided "as is", without warranty of any kind, and the authors and copyright holders are not liable for any claims, damages or other liability arising from the software or its use. The full licence text is in [LICENSE](LICENSE) at the repository root.
