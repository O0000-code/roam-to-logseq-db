#!/usr/bin/env python3
"""
Roam JSON  ->  Logseq DB-v2 file-graph  (feeds the official File->DB importer / db_import.cljs)

All conversion rules are EMPIRICALLY VALIDATED on this machine (see _synthesis_decisions.md §3):
  - block refs:  ((roam-uid)) -> [[<mapped-uuid>]]  ; target block gets `id:: <mapped-uuid>`
                 (NOT ((uuid)) — that stays literal in v2.0.1 file import)
  - page links:  [[Title]] kept, resolved by title
  - journals:    "January 25th, 2026" -> journals/2026_01_25.md
  - tasks:       {{[[TODO]]}} -> `TODO ` at block start
  - headings:    Roam heading 1/2/3 -> `# `/`## `/`### `
  - highlight:   ^^x^^ kept (native)
  - tables:      {{[[table]]}} diagonal children -> single GFM table block
  - images:      ![](remote) downloaded to assets/ + rewritten ![](../assets/<file>)
  - slash title: `/` in a page title -> fullwidth `／` (title + all inline links), avoids namespace split
  - timestamps:  create-time/edit-time -> `created-at:: <ms>` / `updated-at:: <ms>`
  - dropped:     roam/css, roam/comments, r/moved pages; {{[[r/moved]]}} blocks
Usage:
  roam_to_logseq.py --input roam.json --out <dir> [--subset "TitleA||TitleB||..."] [--no-download]
  (--subset separator is `||`, NOT comma — Roam journal titles like "January 25th, 2026" contain commas)
"""
import json, re, os, sys, argparse, hashlib, uuid, urllib.parse, urllib.request, collections, unicodedata

# ---------------- deterministic valid-v4 uuid from a roam uid ----------------
def det_uuid(roam_uid):
    h = hashlib.sha1(("roam:" + roam_uid).encode("utf-8")).digest()
    b = bytearray(h[:16])
    b[6] = (b[6] & 0x0f) | 0x40   # version 4
    b[8] = (b[8] & 0x3f) | 0x80   # variant 10xx
    return str(uuid.UUID(bytes=bytes(b)))

ZWSP = "​"
UID_RE   = re.compile(r"\(\(([A-Za-z0-9_\-]{6,})\)\)")          # ((uid))
ALIAS_RE = re.compile(r"\[([^\]]+)\]\(\(\(([A-Za-z0-9_\-]{6,})\)\)\)")  # [txt](((uid)))
IMG_RE   = re.compile(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)")
PAGELINK_RE = re.compile(r"\[\[([^\[\]]+)\]\]")
HASHTAG_RE  = re.compile(r"(?<!\w)#\[\[([^\]]+)\]\]|(?<!\w)#([^\s#\[\]()]+)")
DATE_RE = re.compile(r"^(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:st|nd|rd|th),\s+(\d{4})$")
MONTHS = {m:i+1 for i,m in enumerate(
    "January February March April May June July August September October November December".split())}
ILLEGAL_TITLE = {"/":"／", "\\":"＼", ":":"：", "*":"＊", "?":"？", '"':"＂", "<":"＜", ">":"＞", "|":"｜"}

class Converter:
    def __init__(self, data, download=True):
        self.pages = data
        self.download = download
        self.uid2block = {}            # roam uid -> block dict
        self.all_uids = set()
        self.referenced_uids = set()   # uids actually targeted by some ((uid))
        self.title_map = {}            # original title -> normalized title
        self.url2local = {}            # remote url -> ../assets/<file> (or None on fail)
        self.dl_fail = []
        self.stats = collections.Counter()
        self._index()

    # ---- index every block + page title ----
    def _index(self):
        def walk(n):
            u = n.get("uid")
            if u:
                self.all_uids.add(u); self.uid2block[u] = n
            for c in n.get("children", []) or []:
                walk(c)
        for p in self.pages:
            u = p.get("uid")
            if u: self.all_uids.add(u); self.uid2block[u] = p
            for c in p.get("children", []) or []:
                walk(c)
        # which uids are referenced (block refs + aliases), restricted to real uids
        def scan(s):
            for m in UID_RE.finditer(s):
                if m.group(1) in self.all_uids: self.referenced_uids.add(m.group(1))
            for m in ALIAS_RE.finditer(s):
                if m.group(2) in self.all_uids: self.referenced_uids.add(m.group(2))
        def walk2(n):
            if n.get("string"): scan(n["string"])
            for c in n.get("children", []) or []: walk2(c)
        for p in self.pages: walk2(p)
        # title normalization
        for p in self.pages:
            t = p.get("title", "")
            self.title_map[t] = self._norm_title(t)

    def _norm_title(self, t):
        out = "".join(ILLEGAL_TITLE.get(ch, ch) for ch in t)
        return out

    # ---- page routing ----
    def _is_dropped_page(self, title):
        return title in ("roam/css", "roam/comments", "r/moved") or title.startswith("roam/") or title.startswith("r/")

    def _journal_path(self, title):
        m = DATE_RE.match(title)
        if not m: return None
        mon, day, yr = MONTHS[m.group(1)], int(m.group(2)), int(m.group(3))
        return f"{yr:04d}_{mon:02d}_{day:02d}"

    # ---- image download ----
    def _local_for(self, url):
        if url in self.url2local: return self.url2local[url]
        m = re.search(r"/o/([^?]+)", url)      # firebase: /o/<urlencoded path>
        if m:
            name = os.path.basename(urllib.parse.unquote(m.group(1)))
        else:
            name = os.path.basename(urllib.parse.urlparse(url).path) or "img"
        name = re.sub(r"[^\w.\-]", "_", name)
        if not os.path.splitext(name)[1]:
            name += ".png"
        # de-dup filename collisions from different urls
        base, ext = os.path.splitext(name)
        cand, i = name, 1
        used = {v for v in self.url2local.values() if v}
        while ("../assets/" + cand) in used:
            cand = f"{base}_{i}{ext}"; i += 1
        return cand

    def download_images(self, assets_dir):
        # collect all image urls
        urls = []
        def walk(n):
            for m in IMG_RE.finditer(n.get("string","") or ""):
                urls.append(m.group(2))
            for c in n.get("children", []) or []: walk(c)
        for p in self.pages: walk(p)
        urls = list(dict.fromkeys(urls))            # unique, order-preserving
        os.makedirs(assets_dir, exist_ok=True)
        for url in urls:
            fn = self._local_for(url)
            dst = os.path.join(assets_dir, fn)
            if not self.download:
                self.url2local[url] = "../assets/" + fn; continue
            if os.path.exists(dst) and os.path.getsize(dst) > 0:   # reuse already-fetched
                self.url2local[url] = "../assets/" + fn; self.stats["img_cached"] += 1; continue
            try:
                req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=45) as r, open(dst,"wb") as f:
                    f.write(r.read())
                self.url2local[url] = "../assets/" + fn
                self.stats["img_ok"] += 1
            except Exception as e:
                self.url2local[url] = None
                self.dl_fail.append((url, str(e)))
                self.stats["img_fail"] += 1

    # ---- string conversion (inline) ----
    def convert_string(self, s):
        if not s: return ""
        s = s.replace(ZWSP, "")
        # strip any residual {{[[table]]}} marker (clean diagonal tables are handled
        # before this path; only degenerate/flattened tables reach here — keep their
        # data as text, drop the ugly literal marker)
        s = s.replace("{{[[table]]}}", "")
        # Roam allows inline-opened code fences (e.g. `prose：```python\n…`). A fence
        # not at line-start isn't recognized by mldoc, so the code parses as markdown
        # and the CLOSING ``` opens a runaway fence that swallows following blocks.
        # Force every ``` onto its own line (outliner indent is stripped when mldoc
        # extracts block content, so a fence at content-line-start parses correctly).
        s = re.sub(r"(?<=[^\n`])```", "\n```", s)
        # aliases first: [txt](((uid))) -> [[uuid]]
        def alias_sub(m):
            uid = m.group(2)
            if uid in self.all_uids:
                self.stats["alias"] += 1
                return f"[[{det_uuid(uid)}]]"
            return m.group(0)
        s = ALIAS_RE.sub(alias_sub, s)
        # block refs: ((uid)) -> [[uuid]] (only real uids; false positives stay literal)
        def ref_sub(m):
            uid = m.group(1)
            if uid in self.all_uids:
                self.stats["blockref"] += 1
                return f"[[{det_uuid(uid)}]]"
            return m.group(0)
        s = UID_RE.sub(ref_sub, s)
        # embeds: block-ref sub above already turned inner ((uid)) into [[uuid]];
        # normalize Roam wrapper `{{embed: ...}}`/`{{[[embed]]: ...}}` -> `{{embed ...}}`
        if "embed" in s:
            s2 = re.sub(r"\{\{(?:\[\[)?embed(?:\]\])?:\s*", "{{embed ", s)
            if s2 != s: self.stats["embed"] += 1
            s = s2
        # obscure Roam {{[[∆]]:...}} macro (no Logseq equivalent) -> drop
        s = re.sub(r"\{\{\[\[∆\]\]:[^{}]*\}\}", "", s)
        # tasks: leading {{[[TODO]]}} / {{[[DONE]]}}
        s = re.sub(r"^\s*\{\{\[?\[?TODO\]?\]?\}\}\s*", "TODO ", s)
        s = re.sub(r"^\s*\{\{\[?\[?DONE\]?\]?\}\}\s*", "DONE ", s)
        # hashtags -> page ref (6 total)
        def tag_sub(m):
            name = m.group(1) or m.group(2)
            self.stats["hashtag"] += 1
            return f"[[{self.title_map.get(name, self._norm_title(name))}]]"
        s = HASHTAG_RE.sub(tag_sub, s)
        # page links: rewrite slash/illegal titles to normalized
        def link_sub(m):
            inner = m.group(1)
            # a [[uuid]] we just produced -> leave as is
            if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", inner):
                return m.group(0)
            norm = self.title_map.get(inner, self._norm_title(inner))
            return f"[[{norm}]]"
        s = PAGELINK_RE.sub(link_sub, s)
        # images: rewrite to local asset path if downloaded
        def img_sub(m):
            alt, url = m.group(1), m.group(2)
            loc = self.url2local.get(url)
            return f"![{alt}]({loc})" if loc else m.group(0)
        s = IMG_RE.sub(img_sub, s)
        # latex: inline $$..$$ (with other text) -> $..$ ; standalone stays $$..$$
        s = self._latex(s)
        return s

    def _latex(self, s):
        if "$$" not in s: return s
        stripped = s.strip()
        # standalone single formula block -> keep $$..$$
        if re.fullmatch(r"\$\$[^$]+\$\$", stripped):
            return s
        # otherwise inline: $$x$$ -> $x$
        return re.sub(r"\$\$([^$]+?)\$\$", r"$\1$", s)

    # ---- table (diagonal children -> GFM) ----
    def build_table(self, tblock):
        rows = tblock.get("children", []) or []
        table = []
        for row in rows:
            cells, node = [], row
            while node is not None:
                cells.append(self._cell(node.get("string","")))
                kids = node.get("children", []) or []
                node = kids[0] if kids else None
            table.append(cells)
        if not table: return ""
        ncol = max(len(r) for r in table)
        table = [r + [""]*(ncol-len(r)) for r in table]
        out = ["| " + " | ".join(table[0]) + " |",
               "| " + " | ".join(["---"]*ncol) + " |"]
        for r in table[1:]:
            out.append("| " + " | ".join(r) + " |")
        self.stats["table"] += 1
        return "\n".join(out)

    def _cell(self, s):
        s = self.convert_string(s or "")
        return s.replace("|", "\\|").replace("\n", "<br>").strip()

    def _is_table(self, block):
        s = (block.get("string","") or "").strip()
        return s in ("{{[[table]]}}", "{{table}}")

    def _is_rmoved(self, block):
        return "{{[[r/moved]]}}" in (block.get("string","") or "") or "{{r/moved}}" in (block.get("string","") or "")

    # ---- render one block subtree ----
    def render_block(self, block, depth, lines):
        if self._is_rmoved(block):
            self.stats["dropped_rmoved"] += 1
            return
        tab = "\t" * depth
        if self._is_table(block):
            gfm = self.build_table(block)
            first, *rest = gfm.split("\n")
            lines.append(f"{tab}- {first}")
            for r in rest:
                lines.append(f"{tab}  {r}")            # continuation lines align past "- "
            self._emit_props(block, depth, lines, multiline=True)   # table is multi-line
            return                                     # table consumes its children
        content = self.convert_string(block.get("string","") or "")
        h = block.get("heading")
        is_task = content.startswith("TODO ") or content.startswith("DONE ")
        if h in (1,2,3) and not is_task:
            content = ("#"*h) + " " + content
        # a block may be empty (structural) — still render "-"
        first, *rest = content.split("\n") if content else [""]
        lines.append(f"{tab}- {first}")
        for r in rest:
            lines.append(f"{tab}  {r}")
        # A blockquote (`> …`) also swallows following indented lines as quote
        # continuation, absorbing property lines — treat it like multi-line.
        absorbing = bool(rest) or content.lstrip().startswith(">")
        self._emit_props(block, depth, lines, multiline=absorbing)
        for c in block.get("children", []) or []:
            self.render_block(c, depth+1, lines)

    def _emit_props(self, block, depth, lines, multiline=False):
        tab = "\t" * depth
        props = []
        u = block.get("uid")
        if u and u in self.referenced_uids:
            props.append(f"id:: {det_uuid(u)}")
        # Multi-line block content (tables, \n-blocks) absorbs trailing property
        # lines into the block text (mldoc reads them as content continuation).
        # Skip timestamps there so no literal "created-at::" leaks into content.
        # (No referenced block is multi-line — dangling scan = 0 — so id:: is safe;
        # the post-import dangling scan re-verifies this each run.)
        if not multiline:
            if block.get("create-time"):
                props.append(f"created-at:: {int(block['create-time'])}")
            if block.get("edit-time"):
                props.append(f"updated-at:: {int(block['edit-time'])}")
        for p in props:
            lines.append(f"{tab}  {p}")

    # ---- render a page -> (relative path, text) ----
    def render_page(self, page):
        title = page.get("title","")
        if self._is_dropped_page(title):
            self.stats["dropped_page"] += 1
            return None
        jd = self._journal_path(title)
        rel = f"journals/{jd}.md" if jd else f"pages/{self._norm_title(title)}.md"
        lines = []
        for c in page.get("children", []) or []:
            self.render_block(c, 0, lines)
        if not lines:
            lines = ["- "]                # ensure file non-empty
        self.stats["page"] += 1
        return rel, "\n".join(lines) + "\n"

    # ---- full run ----
    def run(self, out_dir, subset=None):
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(os.path.join(out_dir,"logseq"), exist_ok=True)
        with open(os.path.join(out_dir,"logseq","config.edn"),"w") as f:
            f.write('{:preferred-format "markdown"\n :preferred-workflow :todo\n'
                    ' :journal/page-title-format "MMM do, yyyy"}\n')
        self.download_images(os.path.join(out_dir,"assets"))
        pages = self.pages
        if subset:
            want = set(subset)
            pages = [p for p in self.pages if p.get("title") in want]
        for p in pages:
            r = self.render_page(p)
            if not r: continue
            rel, text = r
            dst = os.path.join(out_dir, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            # if two titles normalize to same filename, append marker (rare)
            if os.path.exists(dst):
                base,ext = os.path.splitext(dst); dst = base+"__dup"+ext
            with open(dst,"w") as f:
                f.write(text)
        return self.stats

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--subset", default=None, help="'||'-separated page titles for a test subset (|| not comma; Roam journal titles contain commas)")
    ap.add_argument("--no-download", action="store_true")
    a = ap.parse_args()
    data = json.load(open(a.input))
    subset = [t.strip() for t in a.subset.split("||")] if a.subset else None
    conv = Converter(data, download=not a.no_download)
    stats = conv.run(a.out, subset=subset)
    print("Stats:", dict(stats))
    print("Referenced uids (get id::):", len(conv.referenced_uids))
    if conv.dl_fail:
        print(f"Image download failures ({len(conv.dl_fail)}):")
        for u,e in conv.dl_fail[:10]: print("  ", u[:90], "->", e)
