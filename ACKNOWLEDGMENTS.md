# Acknowledgments

roam-to-logseq-db does one narrow thing — turn a Roam JSON export into a Logseq
**file graph** — and then hands that file graph to **Logseq's own official importer**
to build the DB graph. It stands on Logseq's engine and on the prior art of the
Roam→Logseq community.

## Standing on

| Project | Role here | |
|---|---|---|
| **Logseq** — its `File → DB graph` importer (`deps/graph-parser`) | the engine that actually builds the DB graph; this tool only prepares its input | <https://github.com/logseq/logseq> |
| **Logseq OG** — `roam.cljs` | the authoritative Roam-conversion semantics we followed (uid→uuid mapping, block-ref handling, date-page detection); no code copied, approach studied | <https://github.com/logseq/og> |

## Prior art — file-version Roam→Logseq tools we learned from

All of these target the **old file/Markdown Logseq**; none target the DB version. They
informed the conversion and asset-download logic.

| Project | Borrowed idea | |
|---|---|---|
| **sebastianpech/roamtologseq** | Roam JSON cleanup + Firebase asset regexes | <https://github.com/sebastianpech/roamtologseq> |
| **romilly/logseq-migration** | localizing remote assets after import | <https://github.com/romilly/logseq-migration> |
| **myles/roam-research-to-sqlite** | daily-note uid → date parsing | <https://github.com/myles/roam-research-to-sqlite> |

## The converter itself

`scripts/roam_to_logseq.py` uses the **Python standard library only** — no third-party
runtime dependencies. Everything it needs to run Logseq's importer (Node, babashka,
better-sqlite3, nbb-logseq) belongs to Logseq's own toolchain, not to this project;
see `references/toolchain-setup.md`.

## Author

**Bo** — method, converter, and the gotchas that make it survive a real graph.
