# QC and troubleshooting

Two verification layers: a **cheap file-graph sweep** before the slow import, and a **DB QC** after.
Do both — the sweep catches converter regressions in seconds; the DB QC proves fidelity.

## File-graph sweep (before import, seconds)

Run against the converter's output dir:

```bash
FG=<file-graph-dir>
grep -rl '{{\[\[table\]\]}}' "$FG/pages" "$FG/journals" | wc -l   # expect 0 (all tables converted)
grep -rl 'firebasestorage' "$FG/pages" "$FG/journals" | wc -l     # expect 0 (images localized)
grep -rn '^\s*id:: ' "$FG/pages" | head                            # block-ref targets carry id::
# file count ≈ (source pages − dropped) ; journals separate:
echo "$(find "$FG/pages" -name '*.md'|wc -l) + $(find "$FG/journals" -name '*.md'|wc -l)"
```

To inspect raw tabs/newlines in a generated `.md` (mac `cat` is often `bat`), use Python `repr()`,
not `cat -A`.

## DB QC (after import)

**Always `pkill -9 -f "logseq_db_<name>"` first** — a stale worker returns old data. Then:

```bash
cd ~/.logseq-cli    # the logseq CLI needs its own dir for the db-worker script
q(){ logseq query -g "<name>" --query "$1" -o edn; }

# counts (reconcile against source; block count is lower — see conversion-rules block-math)
q '[:find (count ?p) :where [?p :block/name]]'
q '[:find (count ?b) :where [?b :block/uuid] [?b :block/page]]'
q '[:find (count ?p) :where [?p :block/tags :logseq.class/Journal] [?p :block/journal-day ?d]]'
q '[:find (count ?b) :where [?b :block/tags :logseq.class/Task]]'
q '[:find (count ?a) :where [?a :block/tags :logseq.class/Asset]]'
q '[:find (count ?b) :where [?b :logseq.property/heading ?h]]'

# JOURNAL count MUST equal the source daily-note count. If it's lower, the converter's DATE_RE
# didn't match this graph's daily-note title format → daily notes silently became ordinary pages.
# (PAGE count, by contrast, is normally HIGHER than source: links/tags pointing at not-yet-created
#  pages auto-create placeholder pages. Rising page count is expected, not an error.)

# THE critical check — dangling refs (a [[uuid]] that resolved to nothing becomes a page whose
# title IS a bare uuid). Expect EMPTY.
q '[:find ?t :where [?p :block/name ?n] [?p :block/title ?t]
    [(re-find (re-pattern "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$") ?t)]]'

# property-absorption leak — expect 0 (see gotcha)
q '[:find (count ?b) :where [?b :block/title ?t] [(clojure.string/includes? ?t "created-at::")]]'
# unhandled Roam macros — expect 0
q '[:find (count ?b) :where [?b :block/title ?t] [(clojure.string/includes? ?t "{{")]]'

# timestamps preserved (min should be an OLD epoch-ms, e.g. ~2022, not import time)
q '[:find (min ?t) :where [?b :block/created-at ?t]]'

# assets physically copied
ls "~/logseq/graphs/<name>/assets/" | wc -l
```

Then **spot-check by eye** (the final layer machines can't do): open a table page, an image page,
and a block-ref page in Logseq. Rendering (a table as a grid, an image displaying, a ref jumping)
is the ground truth. Validate this before telling the user it's done.

## Failure → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| QC numbers don't change after a re-import; a fix "didn't take" | **Stale db-worker** holding the old graph in memory | `pkill -9 -f "logseq_db_<name>"`, then re-query. Suspect this first, always. |
| `created-at::` text visible inside block content | Property line absorbed by a **blockquote / code-fence / multi-line** block | Converter skips timestamps on those; if you edited it, re-check the `_absorbs`/multiline logic. |
| A code block "ate" the blocks after it; a stray `#heading` appears | **Inline-opened code fence** (`prose：```lang`) ran away | Converter forces fences onto their own line; verify the `(?<=[^\n\`])\`\`\`` rule survived edits. |
| Literal `{{something}}` in content | An **unhandled Roam macro** | Add a rule in `convert_string`; the audit query above finds them. Only `{{embed}}`/tables/tasks/`∆` were seen in practice. |
| Non-empty dangling scan | A referenced block didn't get its `id::` (e.g. it was multi-line, so `id::` absorbed) | Rare; check the specific uuid's target block. The converter emits `id::` first so it usually survives. |
| Image doesn't display | Either it went through a **direct-DB path** (not File→DB — no file copy) or the **download failed** | Confirm File→DB route + check the converter's download-failure log; dead hosts keep their original URL. |
| Import aborts partway | A **single bad page** | Re-run with `-c` (continue) + read the "N ignored file(s)" line; open that page's `.md` to see the malformed construct. |
| `graph import --type file` "unknown" | There is **no** file-import in `@logseq/cli` | Use the nbb `db_import.cljs` or the GUI (see `toolchain-setup.md`). |

## Recovery

The import is non-idempotent and graphs can't be renamed, so recovery is always: **drop the graph
dir, fix, re-import from scratch.** The converter's deterministic uuids make re-runs reproducible,
so a clean re-run reproduces an identical graph. Keep the source Roam JSON and the file graph until
the user has eyeballed the final result.
