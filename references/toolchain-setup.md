# Running Logseq's File→DB importer

The converter emits a **file graph**; something has to run Logseq's official **File→DB importer**
on it. Two routes. Prefer headless when a Logseq source checkout is available (fully scriptable,
lets you QC and re-run without a human); otherwise the GUI fallback works for anyone.

`logseq graph import` (the `@logseq/cli`) does **NOT** do file→DB — it only supports
`--type edn|sqlite`. There is no `--type file`. So the file→DB step is either the nbb dev script
or the desktop GUI. Don't waste time looking for a CLI flag.

---

## Route A — Headless (nbb `db_import.cljs`)

Needs a **Logseq DB-version source checkout** (the repo that ships `deps/graph-parser`). The
importer script is `deps/graph-parser/script/db_import.cljs` — the *same engine* the GUI uses.

### One-time toolchain setup

`deps/graph-parser` has only ~4 direct deps, so this is bounded (not a full monorepo build).

```bash
GP="<logseq-src>/deps/graph-parser"          # e.g. .../Logseq/logseq-app/deps/graph-parser

# 1. install graph-parser deps (mldoc, sanitize-filename, @logseq/nbb-logseq [git], better-sqlite3)
pnpm --dir "$GP" install

# 2. better-sqlite3's native binary — pnpm v10 skips build scripts by default, so fetch/build it:
BS3=$(find "$GP/node_modules/.pnpm" -type d -path "*/better-sqlite3@*/node_modules/better-sqlite3" | head -1)
( cd "$BS3" && npx --yes prebuild-install || npx --yes node-gyp rebuild )
# verify: ls "$GP/node_modules/better-sqlite3/build/Release/better_sqlite3.node"

# 3. babashka (bb) — nbb-logseq shells out to `bb` to build its dep jar; install as a single binary:
curl -sL https://raw.githubusercontent.com/babashka/babashka/master/install -o /tmp/bb-install.sh
bash /tmp/bb-install.sh --dir "$HOME/.local/bin"
```

Node 20 works; the classpath (`../common`, `../db`, `../outliner`) is auto-resolved from
`graph-parser/nbb.edn`, so no `-cp` gymnastics.

### Run the import

```bash
export PATH="$HOME/.local/bin:<node20-bin>:$PATH"       # bb + node on PATH
cd "$GP"
./node_modules/.bin/nbb-logseq script/db_import.cljs <file-graph-dir> <db-graph-name> -c -V
```

- `<db-graph-name>` with **no `/`** → graph created at `~/logseq/graphs/<name>` (this is where the
  desktop app looks). An absolute path or a name-with-`/` is interpreted as a path — keep it a
  plain name to land in the app's graph list.
- `-V` = validate after import (runs Logseq's own `validate-local-db!`; prints `Valid!` or errors).
- `-c` = continue past a failing page (then read the "N ignored file(s)" line at the end).
- `-C` = extract code fences to `#Code` blocks (optional).
- First run is slow (nbb builds its dep jar via `bb`, downloads jars); later runs are fast.
- Expect ~15 min for ~180k blocks. It prints `Created graph <name>!` then the counts then `Valid!`.

---

## Route B — GUI fallback (any Logseq desktop, no source)

1. Produce the file graph with the converter.
2. In Logseq desktop → three-dot menu → **Import → File to DB graph** → select the file-graph
   directory → give it a graph name.
3. Same importer engine as Route A. One click, no toolchain. The tradeoff: it's manual, so you
   can't script the staging→QC→final loop; you hand the QC spot-check to the user.

---

## Gotchas specific to running the importer

- **The importer creates a NEW graph by name.** It does not merge into an existing one cleanly.
  To use a name that's taken (e.g. an empty placeholder the user pre-made), move the old dir aside
  first: `mv "~/logseq/graphs/<name>" "~/logseq/graphs/<name>.bak-$(date +%s)"`.
- **Target must not be open in Logseq.** If the desktop app holds `<name>`, the direct SQLite write
  conflicts. Quit Logseq (whole app) before importing to a name the app has open; verify with
  `pgrep -f "/Applications/Logseq.app/Contents/MacOS/Logseq"`.
- **A stale CLI db-worker caches the graph.** After import, before querying via `logseq query`,
  kill any worker for that graph: `pkill -9 -f "logseq_db_<name>"` — otherwise you read old data.
- The `.pnpm` store path for better-sqlite3 varies by version; the `find` above locates it robustly.
