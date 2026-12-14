# dev-materials-for-report/

This directory keeps the development process needed for the final report and milestone presentations: the basis for decisions, actual progress, test findings and meeting conclusions. Each record notes the date, what was changed and the verification result, so it can be cited in the report and reproduced.

Development records state the frontend and backend files involved and their dependencies; for example, an API field change affects the backend response, the browser types and the adapter tests at the same time. Test records note the working directory, command, environment, result and scope still to be verified; simulated HTTP responses and integration testing against a real database are recorded separately.

## File overview

| File | Purpose | Corresponding deliverable |
|------|------|--------------|
| [`design-decisions.md`](../../dev-materials-for-report/design-decisions.md) | Design decision records: "why it was done this way" (Chinese only) | Technical report / defence |
| [`development-log.md`](../../dev-materials-for-report/development-log.md) | Timeline-style development log: what was changed when (Chinese only) | Project updates / technical report |
| [`testing-notes.md`](../../dev-materials-for-report/testing-notes.md) | Testing and debugging notes: the bugs found and the fixes (Chinese only) | Technical report / PoC |
| [`meeting-notes.md`](meeting-notes.md) | Meeting records: group meetings and meetings with the supervisor | Project updates / defence |

The current system design starts from the [architecture overview](../architecture.md); backend interfaces, SQL and transactions are in the [backend chapter](../architecture/backend.md), and pages, routes and interactions in the [frontend chapter](../architecture/frontend.md). Tasks and owners are in the [feature list](../../feature-list.csv), and development steps in the [participation guide](../README.md).

## Division of labour with the outer docs/

- **The root `docs/` directory**: stable documents about "the project itself" (requirements, architecture design, course materials)
- **This subdirectory**: documents about "the development process / report materials" (iteration records, decision reasoning, bug investigations, meeting minutes)

## Writing advice

- **Record promptly**: write decisions, problems and outcomes into the corresponding document during development
- **Consistent format**: each record should carry a date `[YYYY-MM-DD]` for easier tracing
- **Aimed squarely at the report**: write the documents as if writing the report, so the content can be reused directly
- **Meeting records**: record the supervisor's suggestions, the conclusions reached and the follow-up tasks, as the basis for communication and improvement
