# Agent entry point

Read [`PROJECT_AGENT.md`](PROJECT_AGENT.md) before making changes. It documents
the application invariants and native verification commands.

Keep changes within the requested scope. Do not commit secrets, fetched live
datasets, or generated artifacts. Run the documented checks before completion.

## Production Deployment

Pushing public `hypertrial/titanskies` does not update www.titanskies.com. Vercel builds the exact app commit pinned by private `hypertrial/titanskies-vercel`. For an authorized release, follow the wrapper’s [promotion procedure](https://github.com/hypertrial/titanskies-vercel#promotion), including for UI-only changes. Before reporting a deployment, run `./scripts/deployment-status <full-public-sha>` in the wrapper and verify the requested change and live scans on https://www.titanskies.com/.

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
