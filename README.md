# nomad-plugin-cawpile

NOMAD plugin for logging and rating books with CAWPILE. Keep reading records and workbook exports outside this repository.

This plugin was generated with FAIRmat’s [NOMAD plugin Cookiecutter template](https://github.com/FAIRmat-NFDI/cookiecutter-nomad-plugin).

## Use the reading log

1. Sign in to NOMAD and open or create a private project.
2. Choose **Create from schema** and select **CAWPILE Book Reading**. Create a separate entry for each reading, including rereads.
3. Enter book metadata, reading dates, medium, and any tracking details. Type dates in `YYYY-MM-DD` format or use the calendar controls. **Reading month** starts at your current month and groups the entry in the dashboard. Choose a past month for an earlier reading. Give each of the seven CAWPILE facets an integer score from 1 to 10. Saving all seven scores calculates the mean out of 10 and the workbook’s half-star rating.
4. Open **Apps → CAWPILE** to filter entries and view reading counts and distributions.

## Workbook plots in the app

The default dashboard uses native Terms widgets for the workbook's pie charts.
Most Terms widgets fit five values, and sidebar Terms filters initially request
five values. The taller genre widget shows more categories. Use **Show more** to
see additional values or search within a filter.

On large screens, the monthly chart and genre widget share the first row, with
the chart occupying two thirds of the width. The following rows use equal-width
cards in the reviewed reading, book, rating, and author order. The final four
cards form two balanced rows. All row edges and heights align. Medium screens
use two columns below the chart and genre, and small screens use one column.

**Reading records per month** is a calendar-month histogram alongside the genre
widget on large screens. It opens on the latest 12 months in the log, with one bar per
month and zero-count months included. Use **Earlier 12 months**, **Later 12
months**, or **Ending month** to move the window, and **Latest 12 months** to
return to the default. Select a bar to toggle that month's filter. The chart
uses the saved Reading month, including the workbook month for imported entries,
and responds to the app's other filters. Moving the view alone does not filter the results.

In the CAWPILE distro, whole-star ratings run from 5 down to 0 and the sidebar's
reading-month terms run from newest to oldest, including when using **Show more**.
The distro applies the packaged `gui/terms-ordering.mjs` and
`gui/monthly-histogram.mjs` helpers to the pinned NOMAD GUI 2.0.1 release.
It fetches the complete rating scale and up to 10,000 month buckets, then orders
them before selecting the visible values. Recent months with fewer readings
remain visible. Other Terms widgets retain their default ordering.

| Workbook plot | Widget or filter |
| --- | --- |
| Books read per month, including DNFs | Reading records per month histogram, latest 12 calendar months |
| Books DNF'ed per month | Reporting month and Status / DNF filters |
| Pages read per month | Reporting month and Pages read filters, pages histogram |
| Hours listened per month | Reporting month and Hours listened filters, hours histogram |
| Book length | Pages read / book length histogram and range filter |
| Genre | Main genre Terms widget |
| Reading method | Reading medium Terms widget |
| Book format | Book format Terms widget |
| Age category | Age category Terms widget |
| Publication year | Publication year Terms widget and year range filter |
| Star rating | Whole-star ratings Terms widget |
| Star rating + half stars | Half-star ratings Terms widget |
| How you got it | How you got it Terms widget |
| Re-reads | Rereads Terms widget |
| Series or standalone | Series or standalone Terms widget |
| Language read in | Language read in Terms widget |
| Book's original language | Original language Terms widget |
| Number of books per author | Books per author Terms widget |
| Books per publisher | Books per publisher Terms widget |
| New or returning author | New or returning author Terms widget |
| POC author | POC author Terms widget |
| POC author breakdown | Author identity breakdown Terms widget |
| Written by | Written by Terms widget |
| Nationality | Author nationality Terms widget |
| LGBTQ+ rep | LGBTQ+ representation Terms widget |
| LGBTQ+ breakdown | LGBTQ+ representation breakdown Terms widget |

Month filters select the relevant records. The native histograms show record
counts by page or hour range. They do not sum pages or hours by month. Monthly
sum charts remain planned for a later dashboard. Empty chart placeholders have
no plotted dimension. Additional filters cover disability representation,
series milestones, clubs, readathons, translation, and review status.

Whole stars use the workbook's independent score ranges rather than rounded
half stars. Publication-year terms are derived from the numeric year. Reprocess
existing entries after installing this update to populate these derived fields.

## Look up book metadata (read-only preview)

Open Library lookup is available as a reusable Python service and a command.
It is independent of NOMAD archives and the ELN, so a future submission dashboard
can call the same service. A registered NOMAD action and native ELN review controls
provide the workflow described below.

### Use the reading form

Create a **CAWPILE Book Reading**, enter its title, and open **Find book metadata**.
For an older entry, add that optional subsection before using its controls.
Use **Save** for your own Book edits before choosing a candidate. The selection
action resolves the catalogue result and preserves pending edits elsewhere.
Wait for each action to finish before choosing the next one.

1. **Title** defaults to the title in Book metadata. Add an optional **Author**
   hint, then click **Find book candidates**. Only complete-title matches are
   offered, ignoring case and punctuation, including matching translated titles.
   Search checks up to 50 catalogue candidates before ranking the shortlist
   (10 by default, up to 25). It reports when further matches may exist outside
   that window. Hints rerank matching books without excluding them at the provider.
   If this misses the book, **Broader title search** tries bounded common spelling
   variants and relaxed title matching, then orders candidates by title and hint
   relevance. It can return near matches; always check the selected title.
2. Open a book candidate, labelled by **author — first publication year**, and
   click **Find editions**. Its editions load automatically and the first
   edition opens. **Book candidates** remain available while you browse
   **Edition candidates**, so you can return and choose another book. A new search
   replaces the book results. If you cannot identify your edition, choose
   **Continue without an edition** to fill the available work details and open
   **Book** for editing. Confirm before clearing any edition details filled by
   a previous lookup.
3. Editions are labelled by **publisher — year — translator — language — pages**, where those
   credits are available. Language, format, page count, ISBN, and other
   distinguishing fields appear first. Repeated summaries include a catalogue
   identifier to distinguish them. Click **Choose this edition** to fill the
   available metadata directly into **Book** and open that form.
   Use **Next edition page** or **Previous edition page** to browse the rest.
   Up to 100 editions are ranked together before paging (a page-aligned window
   for other page sizes); larger catalogues are ranked within each window.
4. Edit any values directly in **Book** and use **Save** for your corrections.
   Selection fills blank fields and asks for confirmation before replacing or
   clearing prior catalogue values. Values you enter or edit are preserved.
   Review any retained values listed under **Check retained fields**.

For a **Finished** entry, choosing an edition can fill **Reading → Pages read**
from its page count. For other statuses the count appears as a suggestion. You
can enter or edit pages in every status. If the status changes from Finished,
saving clears an automatic total and displays a note. Manual counts, including
partial counts, stay saved.

After choosing a book or edition, check **Suggested main genres**, **Suggested
subgenres**, and **Suggested series** in **Book**. Open a suggestion to see the
matched Open Library evidence. **Use this suggestion** fills blank fields and
preserves conflicting saved values. Accepting a verified series can also set
**Reading → Series or standalone**. Edit any accepted values directly. A new
selection refreshes the suggestions. A record without a verified series link
leaves the series undecided.

Each lookup waits up to 25 seconds and loads its result automatically.
**More search options** opens ISBN lookup, language, publisher, year, and medium
hints, candidates per page, edition pagination, and recovery controls.
**Load lookup results** collects a slower or interrupted lookup without
starting another catalogue request. Opening the extra controls preserves older
saved search hints and makes no catalogue request.

**Catalogue work title** preserves the canonical work title, which may be in the
original language. **English title** is proposed only when an English edition
verifies it. The canonical work title is not assumed to be the original.
Translator labels use explicit named translator credits in Open Library's
[edition contributors](https://github.com/internetarchive/openlibrary/blob/master/openlibrary/templates/type/edition/view.html);
missing credits are left unknown.
Some work records list translators as unqualified authors. Such credits carry a
warning in the candidate details. Selecting the record fills its available names;
check these credits in Book and edit them as needed.
Explicit edition author credits take precedence over ambiguous work credits.

**Original publication year** (`book.publication_year`) comes from the work's
first-publication date or its saved matching search record, never an edition date.
**Edition publication year** is separate. An unavailable original year stays
unknown. Selecting a result can update a year filled by an earlier lookup. The old
`first_publication_year` field remains readable for compatibility but is hidden.
Original language is proposed only from explicit `original_languages` or
`translated_from` metadata. The complete source snapshots also retain subjects,
physical format, and other catalogue fields. Subjects do not identify the user's
genre, and physical binding does not identify literary form or the medium read.

Changing search inputs requires a new lookup. Re-loading an already filled
result preserves later manual edits. Choose a candidate again to make a new
selection. Ordinary saves and reprocessing run without a catalogue request.
Personal reading details, scores, reviews, genres, and identity tracking are
preserved. Catalogue subjects do not replace personal genre choices. Accepted
selection updates retain their previous values and per-field provenance, and saved
source snapshots remain available after subsequent lookups.

The distro includes a version-checked GUI 2.0.1 compatibility patch. CAWPILE's
action buttons use NOMAD's edit endpoint so untouched, unopened subsections survive;
the release's default action saver can omit them when replacing the raw file.

The form launches `nomad_plugin_cawpile.actions:book_metadata_action`; a future
dashboard can launch this same action with `BookLookupRequest`. Supported
operations are `search`, `editions`, and `resolve`. The action only returns
metadata. Review/apply logic is separately reusable from `metadata.enrichment`.
The native ELN consumes and saves button triggers before dispatch, so reopening,
ordinary saves, and reprocessing cannot repeat a completed button request.
A crash after dispatch may leave an action visible in NOMAD Actions without its
ID saved in the entry; it requires an explicit new request rather than automatic
redispatch. Results are checked against the owning user, project, reading entry,
and request before loading. ELN actions use the project's main-author identity,
following NOMAD's schema-action pattern; direct action requests use the signed-in
user. A deployment needs one CPU lookup worker/executor to preserve the shared
rate limit. The CAWPILE distro configures this single executor.

### Use the read-only command

A title alone is sufficient:

```sh
cawpile-books search --title 'The Midnight Library' --limit 5
cawpile-books search --title 'The Midnigth Library' --broad --limit 5
```

Optional `--author`, `--publisher`, `--language`, `--year`, and `--medium` hints
rerank the returned shortlist. They do not exclude results at the provider, since
existing metadata may be inaccurate. Search returns at most 25 work candidates;
a truncated shortlist can miss the intended book. Ranking scores are heuristics,
not match probabilities. Same-title works remain separate. Collections and
apparent summaries/study guides are flagged and ranked lower unless requested.

Work discovery does not identify the edition read. List editions of a selected
work, then retrieve a selected edition and its linked work/author details:

```sh
cawpile-books editions --record-id /works/OL20965973W --limit 5
cawpile-books resolve --record-id /books/OL32532668M
cawpile-books search --isbn '0-14-032872-6'
```

All operations produce JSON proposals requiring selection, with source snapshots,
retrieval times, SHA-256 fingerprints, match evidence, and warnings. Edition year,
first publication year, edition language, and catalog page count are distinct.
Original language and personal reading fields are not inferred. No operation
uploads, applies changes, or modifies a NOMAD entry. `--output PATH` creates a
report and refuses to overwrite an existing file. Reports for personal searches
should stay outside Git repositories. Errors use a nonzero exit status; an empty
search result is a successful `no_matches` response.

The provider uses HTTPS JSON endpoints, validates ISBN check digits, limits linked
author reads to five, and fetches one page at a time. It shares a conservative
one-request-per-second limiter across clients in the same process, including
redirects and retries. Each client caches up to 32 responses for 24 hours (missing
records for at most five minutes). Retries and response sizes are bounded, and
long `Retry-After` delays return a retryable failure rather than retrying early.
Set `CAWPILE_BOOKS_USER_AGENT` to identify the application and its contact before
regular use. Cache and rate limiting are process-local; multiworker action
integration will need a shared coordinator or a single lookup worker.
[Open Library API usage](https://openlibrary.org/developers/api).

```python
from nomad_plugin_cawpile.metadata import (
    BookLookupService,
    LookupQuery,
    OpenLibraryProvider,
)

service = BookLookupService(OpenLibraryProvider())
report = service.lookup(LookupQuery(title='The Midnight Library')).to_dict()
```

Provider and matching tests run offline, including frozen public catalogue
examples. The real reading log is not part of the test fixtures.

## Import a workbook

Install the optional importer dependencies with `uv pip install -e '.[import]'`.
Run the conversion from this repository, giving the workbook's reporting year explicitly.

```sh
cawpile-import '/path/to/workbook.xlsx' --year 2026
```

The default dry run prints aggregate checks and a warning count. To write archives,
a ZIP, and a conversion report, choose a private output directory outside Git repositories.

```sh
umask 077
cawpile-import '/path/to/workbook.xlsx' --year 2026 --write --output-dir /private/path/readings
```

Create a private NOMAD project and upload `readings.zip`. Keep its project ID in
`destination.json` beside the export using the keys `api_url` and `upload_id`.
The converter preserves workbook reporting months, dates, blanks, and false flags.
It recalculates ratings from the seven inputs and records ambiguous or unmapped cells
in the private conversion report. Each author cell is retained as credited in the source.

For scripted uploads and resumes, provide a NOMAD personal access token through
`NOMAD_PAT` with upload read/write permissions. Use the same project ID and output directory.
This command preflights every remote archive and prints the missing and identical counts.

```sh
cawpile-import '/path/to/workbook.xlsx' --year 2026 --output-dir /private/path/readings --upload-id PROJECT_ID
```

Add `--write --apply` to upload missing files. Identical files are skipped, and an
edited local or remote archive stops the operation. Uploads use the API's overwrite
protection and process files individually. After a processing failure, inspect the
project and reprocess it once the underlying issue is resolved.

## Development

To develop this plugin locally, clone the project and create a virtual environment with Python 3.11 or 3.12.
```sh
git clone https://github.com/JFRudzinski/nomad-plugin-cawpile.git
cd nomad-plugin-cawpile
python3.11 -m venv .pyenv
. .pyenv/bin/activate
```

Make sure to have `pip` upgraded:
```sh
pip install --upgrade pip
```

We recommend installing `uv` for fast pip installation of the packages:
```sh
pip install uv
```

Install the `nomad-lab` package:
```sh
uv pip install -e '.[dev]'
```

### Run the tests

You can run locally the tests:
```sh
python -m pytest -sv tests
```

The dependency-free GUI ordering tests use Node.js 22 or newer.

```sh
node --test tests/gui/*.test.mjs
```

where the `-s` and `-v` options toggle the output verbosity.

Our CI/CD pipeline produces a more comprehensive test report using the `pytest-cov` package. You can generate a local coverage report:
```sh
uv pip install pytest-cov
python -m pytest --cov=src tests
```

### Run linting and auto-formatting

We use [Ruff](https://docs.astral.sh/ruff/) for linting and formatting the code. Ruff auto-formatting is also a part of the GitHub workflow actions. You can run locally:
```sh
ruff check .
ruff format . --check
```

### Debugging

For interactive debugging of the tests, use `pytest` with the `--pdb` flag. We recommend using an IDE for debugging, e.g., _VSCode_. If that is the case, add the following snippet to your `.vscode/launch.json`:
```json
{
  "configurations": [
      {
        "name": "<descriptive tag>",
        "type": "debugpy",
        "request": "launch",
        "cwd": "${workspaceFolder}",
        "program": "${workspaceFolder}/.pyenv/bin/pytest",
        "justMyCode": true,
        "env": {
            "_PYTEST_RAISE": "1"
        },
        "args": [
            "-sv",
            "--pdb",
            "<path-to-plugin-tests>",
        ]
    }
  ]
}
```

where `<path-to-plugin-tests>` must be changed to the local path to the test module to be debugged.

The settings configuration file `.vscode/settings.json` automatically applies the linting and formatting upon saving the modified file.

### Documentation on Github pages

To view the documentation locally, install the related packages using:
```sh
uv pip install -r requirements_docs.txt
```

Run the documentation server:
```sh
mkdocs serve
```

## Adding this plugin to NOMAD

Currently, NOMAD has two distinct flavors that are relevant depending on your role as an user:
1. [A NOMAD Oasis](#adding-this-plugin-in-your-nomad-oasis): any user with a NOMAD Oasis instance.
2. [Local NOMAD installation and the source code of NOMAD](#adding-this-plugin-in-your-local-nomad-installation-and-the-source-code-of-nomad): internal developers.

### Adding this plugin in your NOMAD Oasis

Read the [NOMAD plugin documentation](https://nomad-lab.eu/prod/v1/staging/docs/howto/oasis/plugins_install.html) for all details on how to deploy the plugin on your NOMAD instance.

### Adding this plugin in your local NOMAD installation and the source code of NOMAD

We now recommend using the dedicated [`nomad-distro-dev`](https://github.com/FAIRmat-NFDI/nomad-distro-dev) repository to simplify the process. Please refer to that repository for detailed instructions.

## Publish note
In the [GitHub actions workflow](./.github/workflows/publish.yml) for publishing the nomad-plugin-cawpile plugin to PyPI, we commented out the `deploy` job . If you want to publish the plugin to `PyPI`, you need to set up your project in `PyPI`. There are several online tutorials on publishing a Python package to PyPI, e.g., [How to Publish a Python Package to PyPI](https://realpython.com/pypi-publish-python-package/). After that, you can uncomment the `deploy` job in the workflow file and push the changes to GitHub. The workflow will be triggered and the package will be published to `PyPI` when you create a new release on GitHub.

### Template update

We use [`cruft`](https://github.com/cruft/cruft) to update the project based on template changes. To run the check for updates locally, run `cruft update` in the root of the project. More details see the instructions on [`cruft` website](https://cruft.github.io/cruft/#updating-a-project).

## Main contributors
| Name | E-mail     |
|------|------------|
| CAWPILE contributors | [JFRudzinski@users.noreply.github.com](mailto:JFRudzinski@users.noreply.github.com)
