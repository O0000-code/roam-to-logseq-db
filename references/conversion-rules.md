# Conversion rules: Roam construct → Logseq DB v2

What `scripts/roam_to_logseq.py` does to each Roam construct, and the empirical reason. You rarely
need to touch these — but when a graph has a construct that renders wrong, this is where to look.
The script's inline comments mirror this table.

| Roam construct | Logseq DB v2 target | How | Why / gotcha |
|---|---|---|---|
| Block ref `((uid))` | `[[<uuid>]]` at ref site + `id:: <uuid>` on target block | map each roam-uid → deterministic uuid (v4-form from a hash of the uid); emit `id::` only on blocks that are actually referenced | **`((uuid))` stays literal in v2's file importer — only `[[uuid]]` resolves.** Verified empirically; contradicts a plain source read. |
| Page link `[[Title]]` | `[[Title]]` (unchanged) | keep as-is | File→DB resolves page links **by title** — no uuid backfill needed (unlike block refs). |
| Block alias `[txt](((uid)))` | `[[<uuid>]]` | same map; label dropped | Rare; DB alias-ref support is shaky. Verify the one or two by hand. |
| Daily note page "January 25th, 2026" | `journals/2026_01_25.md` | parse `Month Dth, YYYY` → `YYYY_MM_DD`; inline `[[Month Dth, YYYY]]` refs resolve to the same journal | File→DB turns `journals/*.md` into real `#Journal` nodes with `journal-day`. |
| `{{[[TODO]]}}` (leading) | `TODO ` at block start | strip the macro wrapper, prepend `TODO ` | Marker must be at **position 0** or it's not a task. DB status set = Backlog/Todo/Doing/In Review/Done/Canceled; `{{[[TODO]]}}`→Todo. |
| `{{[[DONE]]}}` (leading) | `DONE ` at block start | same handling as TODO | This export had 0 DONE, but the converter handles it for other graphs. |
| Hashtag `#tag` / `#[[tag]]` | `[[tag]]` (page ref) | rewrite to a page link | Keeps these (usually plain organizational tags) as ordinary page refs instead of DB "new-tag"/supertag structures. Low volume in practice. |
| Heading (Roam `heading: 1/2/3`) | `# ` / `## ` / `### ` prefix | prepend hashes to content | mldoc parses markdown headings natively; skip for TODO blocks (marker must stay at start). |
| `{{[[table]]}}` (diagonal children) | one **GFM** table block | each direct child = a row; columns = the first-child chain; escape `|`, join to `| a | b |` grid; consume the child subtree | Roam tables are a read-only display grid; a GFM single-block table preserves the visual content losslessly. Degenerate tables (marker with data jammed inline) → strip marker, keep data. |
| `^^highlight^^` | `^^highlight^^` (unchanged) | **zero conversion** | Logseq's native highlight IS `^^` (same as Roam); mldoc also accepts `==`, but converting is a needless risk. |
| Image `![](remote)` | `![](../assets/<file>)` + downloaded file | download (Firebase / GitHub raw / etc.) into `assets/`; dedup by URL; failed download → keep original URL + log | **Roam images live in Roam's Firebase bucket and die when the user leaves Roam — localize NOW.** File→DB copies `assets/` and builds `#Asset` nodes. |
| Slash-in-title page `社交问题/困扰` | fullwidth `／` in title + all inline links | map `/` (and other FS-illegal chars) → fullwidth; sync inline `[[...]]` | `/` in a DB page title triggers namespace splitting + empty parent pages. Fullwidth `／` keeps the literal title. |
| `{{embed: ((uid))}}` | `{{embed [[<uuid>]]}}` | normalize wrapper (drop Roam's colon), inner → `[[uuid]]` | Ordering matters: normalize the embed wrapper AFTER block-ref conversion (else the regex misses the already-converted inner). |
| Roam `create-time` / `edit-time` | `created-at:: <ms>` / `updated-at:: <ms>` block props | emit as block properties | File→DB reads these into `:block/created-at/updated-at`. **Skip on blockquote / code-fence / multi-line blocks** — those swallow the property line into content. |
| Inline LaTeX `$$…$$` mid-sentence | `$…$` | if the block has other text, downgrade to inline `$…$`; standalone stays `$$…$$` | Roam uses `$$` for inline; Logseq `$$` is display/block. Strip zero-width spaces (they break KaTeX); leave lone `$` (currency). |
| Code fence ```` ``` ```` opened mid-line | fence forced onto its own line | insert `\n` before any ```` ``` ```` not at line start | An inline-opened fence (`prose：```py`) isn't recognized; the code parses as markdown and the *closing* fence then runs away, swallowing following blocks. |
| `{{[[r/moved]]}}` blocks, `{{[[∆]]:…}}` macros | dropped | delete the block / strip the macro | Roam-internal noise with no Logseq meaning. |
| `roam/css`, `roam/comments`, `r/moved` pages | dropped | excluded from output | System pages; their `/` would also pollute the namespace. |
| Bold `**`, strike `~~`, inline code, external links | unchanged | — | Standard markdown; zero work. |

## Block-count math (sanity, not a bug)

Imported block count is *less* than source block count, and that's correct: each `{{[[table]]}}`
collapses its many diagonal cell-blocks into **one** GFM block, plus dropped system pages / r-moved
blocks. For a graph with N tables averaging ~C cells, expect roughly `N×C` fewer blocks. If the
delta is *far* larger than table-cell-consolidation explains, investigate — something is being
dropped that shouldn't be.
