# Agent entry point

Read [`PROJECT_AGENT.md`](PROJECT_AGENT.md) before making changes. It documents
the application invariants and native verification commands.

Keep changes within the requested scope. Do not commit secrets, fetched live
datasets, or generated artifacts. Run the documented checks before completion.

## Source 412 research

Read the [observation and release timeline](docs/research/source412/timeline.md)
before dating the indexing pattern. Keep the GHCNh version, archive creation
date and observation time separate. Check both `FM12` and `FM94_1` in older
releases. Preserve the original report-type filter when replicating a study.

## Production Deployment

The public repository owns the local GOES-19 dashboard, verification tools, scientific code, methods and reviewed research. Keep raw observations and generated data local. The independent [website repository](https://github.com/hypertrial/titanskies-vercel) maintains its reviewed summary, figure and research citation manually. Public pushes do not deploy the site.

The static website has no hourly fire cron or Blob store. Follow the website repository deployment guide and verify its manually maintained research links. Dashboard deployment checks apply only to the former hosted app.

## Chicago Title Case

Use Chicago title case (18th edition) throughout the app, including dynamic
headlines, headings, controls, navigation, chart and table labels, short status
labels, and matching accessible names. Keep explanatory sentences in sentence
case. Preserve brand names, scientific units, acronyms, identifiers, and data.

Run `npm run check:titles` before submitting UI changes. CI runs it through `npm test`.

## Make commands

Follow [Hypertrial Make v0.1.0](https://github.com/hypertrial/standards/blob/v0.1.0/standards/make.md).
Read the local command mapping in README before running checks. Report required
checks that failed, could not run or gave inconclusive results.
