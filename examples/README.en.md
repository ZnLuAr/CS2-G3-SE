# Equipment and Body Measurement Statistics Example

`statistics_demo.py` uses the project's public View types and the official statistics service to demonstrate the summarised results of fixed equipment, maintenance and body measurement data.

Run it from the repository root after installing the project dependencies. The example does not connect to the database, but importing the project source loads modules that depend on third-party libraries, so the dependencies must be installed first:

```bash
python -m pip install -r requirements/all.txt -r requirements/dev.txt
python -B -X utf8 -m examples.statistics_demo
```

The program calls:

- the equipment, maintenance and body measurement Views in `src/models/contracts.py`;
- the statistics result types in `src/models/statistics.py`;
- `summarize_equipment` and `summarize_measurements` in `src/services/statistics_service.py`.

The output includes equipment counts and status proportions, grouping by location, the maintenance resolution rate, and the number of member body measurement records together with the change in height, weight and body fat between the first and last measurement. The first and last measurement times are converted from UTC to the specified store time zone before display, and terminal control characters in equipment location text are escaped. The example uses fixed data and does not connect to a real database.
