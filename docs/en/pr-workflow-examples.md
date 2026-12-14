# Pull Request Workflow Examples

A Pull Request (PR) is submitted from a personal feature branch to `dev`. Complete the relevant verification in the repository root, then push the feature branch and create the PR; for the specific commands, see the [Team Collaboration Guidelines](../../README.en.md#team-collaboration-guidelines). This document gives a description template and reference cases.

## PR Description Template

When creating a PR, the following structure is recommended:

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

## Real Cases (from Last Semester's OOP Project)

The following are all PRs that actually happened in [CS2-G10-OOP](https://github.com/ZnLuAr/CS2-G10-OOP); you can click through and look:

| PR | Highlights |
|----|------|
| [#2 · PR workflow example](https://github.com/ZnLuAr/CS2-G10-OOP/pull/2) | A PR opened back then specifically for teaching, demonstrating the complete flow and how to write the description |
| [#16 · feat(player)](https://github.com/ZnLuAr/CS2-G10-OOP/pull/16) | A well-formed feature PR: overview → background → changed files → feature implementation, unfolded layer by layer |
| [#13 · feat(inventory)](https://github.com/ZnLuAr/CS2-G10-OOP/pull/13) | A complete PR + code review case: the review pointed out issues such as module placement, interface alignment and boundary conditions, and the work only landed after the author iterated |

## What to Look at in a Code Review

Refer to the checklist in the code review skill (`.agents/skills/code-review/SKILL.md`):

### Core Review Dimensions

- **Business logic**: return type conventions, use of exceptions, transaction management, completeness of business rules
- **Security**: input validation, SQL injection protection, password handling, permission checks
- **Code quality**: naming conventions, single responsibility, complexity control, error handling
- **Elegance of design** (for new features/refactoring): whether the abstraction is appropriate, whether inheritance is reasonable, whether there is a simpler implementation
- **Documentation synchronisation**: whether the system overview, the corresponding backend and frontend architecture chapters, the README, the feature list and the report material correspond to the final changes

### Specific Review Points

- **Does it run**: import paths, naming conflicts, obvious typos
- **Is it in the right place**: whether the change falls in the agreed module location and whether the interface matches the documentation
- **Layering contract**: the use-case layer (Logic) creates and closes the database session and commits or rolls back uniformly; domain services (Service) validate permissions and business rules in the passed-in session; the repository (Repository) executes SQL. Browser pages call use cases through the HTTP API.
- **Boundary conditions**: whether invalid input or failure paths leave side effects (an exception is raised only after half the change is made)
- **Tests**: whether the new behaviour has corresponding test coverage

> During review, point out specific problems, reasons and suggestions to help teammates improve the implementation together.
> PRs and review records are archived on GitHub, and the final report can use them to explain the team collaboration and quality assurance process.

For interface and transaction references, see the [backend architecture](architecture/backend.md); for page, cache and error recovery references, see the [frontend architecture](architecture/frontend.md). In the PR, list the actual results of mock tests, real database tests and browser tests separately, and note the required environment for checks still to be verified.
