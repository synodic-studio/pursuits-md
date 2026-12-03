# Pursuits MD

Pursuits MD is a task tracker for you and your AI assistant. When a conversation ends with something to do, save it as a Markdown ticket. The ticket keeps the task, who should act next, and the result in one place so you can pick it up in a later chat.

Say you’re planning a workshop. You’ll check the room yourself, and you want an assistant to draft the outline. Give each job its own ticket. When the assistant asks the command-line tool what it can work on, it sees the outline. When the outline is ready, it can link the result from the ticket for you to review.

## Try it

With [uv](https://docs.astral.sh/uv/) installed, run this from the repository:

```sh
uv run --script tools/pursuits.py next --vault examples/flat-vault --executor host --today 2028-02-27
```

```text
Plan Workshop | tickets/Plan Workshop.md
```

Open the [workshop ticket](examples/flat-vault/tickets/Plan%20Workshop.md) to see what the assistant would read. The [room check](examples/flat-vault/tickets/Check%20Venue.md) is assigned to a person.

## Use your own notes

1. Put one Markdown file per task in a `tickets/` folder. Use the filename as the task’s title and add its status and who should act in the fields at the top.
2. Give a ticket a start date if it has to wait. Among ready tickets, the earliest deadlines show first.
3. Point `--vault` at your notes and leave off the example’s `--today` date. The command reads the tickets. You and your assistant update them in your editor.

Use any Markdown editor, including Obsidian. The [ticket format and query rules](openspec/flat-ticket-queries.md) cover dependencies, conditional tasks, at-risk deadlines, and birthdays.

## Obsidian diagrams

The original demo shows clickable maps of related tickets in a nested folder layout. See the [example vault](examples/demo-vault/pursuits/README.md) and the [diagram design](openspec/changes/markdown-pursuit-tree/design.md).
