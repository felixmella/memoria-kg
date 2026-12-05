# The project's record

These are the working documents the project was built with, kept as its record. The repository
README is the overview, and `DEMO/README.md` says how to run everything. Read these documents for
why the pipeline is the way it is: the design, the decisions and their evidence, and how the
final graphs were planned and built.

They were written for the working sessions as the work went on, so each one speaks in the
present tense of its day. Where one plans something, `ROADMAP.md` (section 8) and
`DEMO/data/output/EXPERIMENTS.md` say what happened. Their paths are those of the working
folders of the time: `../memoria_app` is the application, now in its own repository,
[memoria-kg-app](https://github.com/felixmella/memoria-kg-app). The report they mention is
the thesis report, written alongside them: it is not part of either repository, and its
numbering has changed since.

| Document | What it holds | Written |
|---|---|---|
| [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) | The design of record of the document-graph pipeline: why the structure changed from triples, the target schema, the extraction rules and checks, the changes to graph construction and alignment, the order of work, the open decisions and the backlog. | 2026-11-16, kept up to date while it was the work document |
| [`REVISION_PLAN.md`](REVISION_PLAN.md) | The revision after the first full run (`corpus-v3-01`): the gaps it showed, with their evidence; the fair triple method; the fixes; their validation on 60 minisites; and the review before the process was frozen (git tag `process-final`). | 2026-11-24 and 25 |
| [`ROADMAP.md`](ROADMAP.md) | What followed the freeze: the graphs to build, the evaluation plan, the application, the report, and in section 8 the runs, with their outcome and cost (git tag `corpus-final`). | 2026-11-24 to 27 |
| [`CONTEXTO_EXTRACCION_V2.md`](CONTEXTO_EXTRACCION_V2.md) | In Spanish: the first design of the document-graph extraction, written before the code. `IMPLEMENTATION_PLAN.md` translates and supersedes it; its section 15 maps the design to the chapters of the report. | November 2026 |
| [`../DEMO/data/output/EXPERIMENTS.md`](../DEMO/data/output/EXPERIMENTS.md) | Every run and build, with its parameters, numbers and cost, and how each table of the evaluation is made. | Throughout |

The order in which they matter: the first stage's triples (the README's "History"), then
`IMPLEMENTATION_PLAN.md` (the document graph), `REVISION_PLAN.md` (the revision and the freeze),
and `ROADMAP.md` (the evaluation and the final runs).
