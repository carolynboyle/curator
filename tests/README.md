# Testing Curator

Run the checks (needs only Docker):

```
scripts/check.sh
```

That runs **Pylint (errors only)** and then **all unit tests**, inside a
container built from this repo's `Dockerfile`. It is exactly what GitHub
Actions runs on every push (`.github/workflows/tests.yml`), so a green run
here and a green run on GitHub mean the same thing.

```mermaid
flowchart TD
    start["scripts/check.sh"] --> build["docker compose build test<br/>(rebuilds only when pyproject.toml<br/>or the Dockerfile changed)"]
    build --> run["docker compose run test<br/>src/, tests/, scripts/ and .pylintrc<br/>are mounted into the container"]
    run --> args{"arguments?"}
    args -- "none" --> errs["pylint --errors-only src/curator"]
    errs -- "errors found" --> stop["stop: fix them and run again"]
    errs -- "clean" --> unit["pytest: all unit tests"]
    unit --> done["pass or fail"]
    args -- "lint [paths]" --> lint["full pylint with .pylintrc<br/>(src/curator and scripts by default)"]
    args -- "anything else" --> other["run that command in the container"]
    gha["GitHub Actions, on every push"] -. "same build, same default run" .-> build
```

The first run builds the test image (a minute or two: it installs the
dependencies, including `dbkit` and `viewkit` from GitHub). After that it
starts in seconds. `src/`, `tests/`, `scripts/` and `.pylintrc` are mounted into the container, so
code edits need no rebuild; rebuild happens automatically when
`pyproject.toml` or the `Dockerfile` change.

## Setting up Docker on the MacBook

Docker Desktop has broken across macOS updates, so use Colima, a
terminal-only Docker runtime, and the same `scripts/check.sh` works unchanged:

```
brew install colima docker docker-compose
mkdir -p ~/.docker/cli-plugins
ln -sfn "$(brew --prefix)/opt/docker-compose/bin/docker-compose" ~/.docker/cli-plugins/docker-compose
colima start
docker ps                 # an empty table means it is working
docker compose version
```

Homebrew installs the compose plugin separately from the `docker` client,
which is why the `ln` line is needed (Linux packages include it). Run
`colima start` after each reboot; `colima stop` frees the memory when you
are not testing. The first `scripts/check.sh` builds the image (several
minutes on a Mac); later runs start in seconds.

## Running part of it

Anything after `scripts/check.sh` runs in the test image instead of the
default checks:

```
scripts/check.sh pytest tests/unit/test_fieldkit.py     # one file
scripts/check.sh pytest -k tab                          # tests matching a name
scripts/check.sh pylint --errors-only src/curator       # errors-only lint
scripts/check.sh lint                                   # full pylint: src/curator and scripts
scripts/check.sh lint src/curator/formload.py           # full pylint on named paths
```

`scripts/check.sh` with no arguments checks for lint *errors* only, which is
what GitHub Actions gates on. `lint` applies every rule in `.pylintrc`
(line length, argument counts, naming, and so on) and is the one to run
before you finish a new module.

## The layers

| Layer | What it covers | Needs | Run it |
|---|---|---|---|
| **Unit** (`tests/unit/`) | Logic and template rendering, with the database mocked | Docker only | `scripts/check.sh` |
| **Integration** (`tests/integration/`) | Round trips against the live `wcyj` database. None written yet. | The steward database | `scripts/check.sh pytest -m integration` |
| **Deploy checklist** ([DEPLOY_CHECKLIST.md](DEPLOY_CHECKLIST.md)) | The real app in a browser, after a deploy | A deployed Curator | Follow the file, by hand or with Claude's browser |

Plain `pytest` skips integration tests (`addopts` in `pyproject.toml`); you
ask for them on purpose.

## Adding tests

- Tests mirror `src/`: `src/curator/web/fieldkit.py` is tested in
  `tests/unit/test_fieldkit.py`.
- Mock the database and anything outside the process; unit tests must not
  need a network or a running Postgres.
- Template markup is tested by rendering the template with Jinja and
  checking the HTML (see `tests/unit/test_detail_panel_template.py`).
- New functionality is not done until it has tests and the checks pass
  (project_rules.md).

## If something fails

- **Pylint reports errors**: fix them; the run stops before the tests.
  Only errors fail the build, not style warnings (`--errors-only`); run
  `scripts/check.sh lint` to see the style warnings too.
- **`failed to connect to the docker API` on the Mac**: Colima is not
  running; `colima start`.
- **The build fails fetching `dbkit` / `viewkit`**: they are installed from
  the dev-utils repo on GitHub; the machine (or the GitHub runner) must be
  able to read it.
- **Stale results after changing dependencies**:
  `docker compose build --no-cache test`.
