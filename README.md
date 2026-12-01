# Pursuits MD 0.1

Markdown tickets with a read-only query CLI and a separate Obsidian diagram helper.

## Query a flat ticket vault

The read-only queries use a flat `tickets/` directory and title-based links. Run the example with [uv](https://docs.astral.sh/uv/).

```sh
uv run --script tools/pursuits.py check --vault examples/flat-vault
uv run --script tools/pursuits.py next --vault examples/flat-vault --executor host --today 2028-02-27
uv run --script tools/pursuits.py at-risk --vault examples/flat-vault --today 2028-02-29
uv run --script tools/pursuits.py birthdays --vault examples/flat-vault --today 2028-02-27
```

Use one outcome per file, a unique title, and a short description with verifiable acceptance criteria. Put status and executor in YAML. Use `parent: '[[Parent Title]]'` for hierarchy and `blocked_by` for actual prerequisites. Put human feedback in a final Notes section and record verified completion in a Change Log or a linked Result.

Use `start` only when work needs to wait and `due` for a real deadline. A due date sorts work without hiding it, even after it passes. `at-risk` includes unfinished host work due within two calendar days and overdue work. Use `triggers` for conditional human and chat plans, and `drafts` for planning.

The vault defaults to the current directory. Set `--tickets-dir` or `--birthday-file` for custom vault-relative paths. The birthday file defaults to `birthdays.md` and uses a `## Birthdays` section with entries like `- **Example Person** - 02-29`. Pass `--json` for structured output or `--today` to replay a date. See the [flat ticket query requirements](openspec/flat-ticket-queries.md).

## Try the diagram example

From this directory, run the helper with [uv](https://docs.astral.sh/uv/). It uses Python 3.11 or newer and PyYAML.

```sh
uv run tools/pursuit_graph.py --vault examples/demo-vault check
uv run tools/pursuit_graph.py --vault examples/demo-vault render
```

Open `examples/demo-vault` as a vault in Obsidian and start with the [example overview](examples/demo-vault/pursuits/README.md). The double-sided node opens the ticket containing the continuation diagram. Diagram links use Obsidian URI support from 1.15.1. Use the overview's Markdown links in other readers.

## Use your own vault

1. Put an overview `README.md` and your tickets under `pursuits/`. Set `--pursuits-dir` for a different vault-relative folder. Set `--vault` when running outside the vault.
2. Use the [example ticket](examples/demo-vault/pursuits/DSK%20-%20Desk%20Setup.md) as a template. Quote IDs in YAML so numeric IDs stay text. Put each child in its parent's ID folder. Write both sides of each relationship as slash-separated wikilinks relative to the vault, with no `.md` suffix.
3. Put the following block in the overview. The helper manages Mermaid blocks immediately preceded by this marker.

   ~~~markdown
   <!-- pursuits-md:graph -->
   ```mermaid
   flowchart LR
   ```
   ~~~

4. Run `render` to update the diagrams and `check` to validate the tree and catch stale diagrams. Use `render --continuation ID` to start a new continuation on a ticket with children. Subsequent runs recognize its marked block.

The helper checks filenames, IDs, parent and child links, folder placement, cycles, status, executor, and completion consistency. It updates diagrams. Edit ticket content, properties, and file placement directly in your vault.

See the [proposal](openspec/changes/markdown-pursuit-tree/proposal.md), [design](openspec/changes/markdown-pursuit-tree/design.md), [requirements](openspec/changes/markdown-pursuit-tree/specs/pursuit-tree/spec.md), and [implementation tasks](openspec/changes/markdown-pursuit-tree/tasks.md) for the broader design.
