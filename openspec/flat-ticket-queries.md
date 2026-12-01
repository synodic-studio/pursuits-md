# Flat Ticket Queries

Tickets are Markdown files immediately beneath the vault-relative ticket directory. The filename stem is the unique title. Each ticket has a YAML status and executor. An optional parent title wikilink describes structure. Optional prerequisite title references require completed work before dispatch. A blocked ancestor pauses its subtree. Open structural parents do not prevent children from becoming ready.

- A validator must return exit 2 for invalid tickets while retaining valid rows. Missing input or invalid query arguments fail the query.
- Optional start and due fields must be quoted or unquoted ISO calendar dates. Ordinary open work becomes eligible on its start date, inclusive. Due dates order open work earliest first, followed by undated work. A past due date never hides ordinary work.
- The at-risk query must list unfinished host work due within two calendar days or overdue, including blocked and claimed work.
- Conditional human or chat work appears in a separate triggers query when eligible. Start and due bound that query inclusively. The CLI treats the condition as text. It does not evaluate the condition or dispatch work.
- The birthday query must read an explicitly located annual source and list occurrences from the selected date through seven days later, inclusive. Leap-day occurrences only exist in leap years. Results sort by occurrence and name. Malformed entries return exit 2 while preserving valid rows.
- All queries are read-only. Ticket metadata does not authorize external actions.
