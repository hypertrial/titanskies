# Agent entry point

Read [`PROJECT_AGENT.md`](PROJECT_AGENT.md) before making changes. It documents
the application invariants and native verification commands.

Keep changes within the requested scope. Do not commit secrets, fetched live
datasets, or generated artifacts. Run the documented checks before completion.

## Production Deployment

The public repository owns the local GOES-19 dashboard, verification tools, scientific code, methods and reviewed research. Keep raw observations and generated data local. The private [website wrapper](https://github.com/hypertrial/titanskies-vercel) pins the public commit. Its static preview uses only the reviewed summary and web figure. Public pushes do not deploy the site.

Until the static preview is approved, keep the current production root and hourly fire cron unchanged. Follow the wrapper deployment guide for cutover and preserve Blob data. Verify previews against the pinned research links. The existing dashboard deployment checks apply only to the legacy hosted app.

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
