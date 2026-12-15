# Agent entry point

Read [`PROJECT_AGENT.md`](PROJECT_AGENT.md) before making changes. It documents
the application invariants and native verification commands.

Keep changes within the requested scope. Do not commit secrets, fetched live
datasets, or generated artifacts. Run the documented checks before completion.

## Chicago Title Case

Use Chicago title case (18th edition) throughout the app, including dynamic
headlines, headings, controls, navigation, chart and table labels, short status
labels, and matching accessible names. Keep explanatory sentences in sentence
case. Preserve brand names, scientific units, acronyms, identifiers, and data.

Run `npm run check:titles` before submitting UI changes. CI runs it through `npm test`.
