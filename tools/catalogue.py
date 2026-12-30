"""The catalogue of the workshop. See README.md; run by the workflows of .github/.

check <entry>...   validate entry files          build <id> <out>   compile one entry into <out>
pending            ids whose version has no release                publish <artifacts> release and sign
"""
import base64, hashlib, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = os.environ.get("GITHUB_REPOSITORY", "SpySpaille/hammer-phoenix-plugins")
PERMISSIONS = {"ui.material", "tool.material", "map.edit", "commands"}
ID = re.compile(r"[a-z0-9-]{1,48}")
VERSION = re.compile(r"\d{1,4}(\.\d{1,4}){0,3}")
MAX_WASM = 8 * 1024 * 1024
CONTEXT = b"hpx-plugins-v1\n"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def entry_problem(pid, e):
    """Why `plugins/<pid>.json` holding `e` is refused, or None."""
    if not ID.fullmatch(pid):
        return "the file name must be <id>.json with a-z, 0-9 and -"
    if not isinstance(e, dict) or set(e) != {"repo", "commit", "dir", "version", "permissions"}:
        return "the fields are repo, commit, dir, version, permissions"
    if not all(isinstance(e[k], str) for k in ("repo", "commit", "dir", "version")):
        return "repo, commit, dir and version are texts"
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}", e["repo"]):
        return "repo is owner/name on GitHub"
    if not re.fullmatch(r"[0-9a-f]{40}", e["commit"]):
        return "commit is the full commit hash"
    if not re.fullmatch(r"[A-Za-z0-9_./-]{1,200}", e["dir"]) or ".." in e["dir"] or e["dir"].startswith("/"):
        return "dir is a folder of the repository"
    if not VERSION.fullmatch(e["version"]):
        return "version is numbers and dots"
    p = e["permissions"]
    if not isinstance(p, list) or not all(isinstance(x, str) and x in PERMISSIONS for x in p):
        return "unknown permission"
    return None


def manifest_problem(pid, e, m):
    """Why the built plugin.json does not match what was reviewed, or None."""
    if not isinstance(m, dict) or set(m) - {"id", "name", "version", "author", "description", "api", "permissions"}:
        return "plugin.json has unknown fields"
    if m.get("id") != pid or m.get("version") != e["version"] or m.get("api") != 1:
        return "plugin.json: id, version or api differs from the entry"
    if sorted(m.get("permissions", [])) != sorted(e["permissions"]):
        return "plugin.json asks for other permissions than the entry"
    for key, limit in (("name", 60), ("description", 300)):
        v = m.get(key, "")
        if not isinstance(v, str) or len(v) > limit or any(c in v for c in "\x1d\x1f\r\n") or (key == "name" and not v.strip()):
            return f"plugin.json: bad {key}"
    return None


def banned(block, pid, e):
    owner = e["repo"].split("/")[0].lower()
    if owner in {a.lower() for a in block.get("authors", [])}:
        return "this author is banned"
    for b in block.get("plugins", []):
        if b.get("id") == pid and (not b.get("versions") or e["version"] in b["versions"]):
            return "this plugin is banned"
    return None


def update_problem(old, new, author, block, pid):
    """Why an update cannot be merged without a maintainer, or None."""
    problem = entry_problem(pid, new) or banned(block, pid, new)
    if problem:
        return problem
    if old is None:
        return "a first publication is reviewed"
    if old["repo"] != new["repo"] or old["repo"].split("/")[0].lower() != author.lower():
        return "only the owner of the same repository"
    if set(new["permissions"]) - set(old["permissions"]):
        return "a new permission is reviewed"
    if tuple(map(int, new["version"].split("."))) <= tuple(map(int, old["version"].split("."))):
        return "the version must grow"
    return None


def entries():
    return {p.stem: load(p) for p in sorted((ROOT / "plugins").glob("*.json"))}


def run(*args, **kw):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kw).stdout


def releases():
    out = run("gh", "api", "--paginate", f"repos/{REPO}/releases?per_page=100", "--jq", ".[] | @json")
    return {r["tag_name"]: r for r in map(json.loads, out.splitlines())}


def check(paths):
    block, bad = load(ROOT / "blocklist.json"), 0
    for path in paths:
        pid = Path(path).stem
        try:
            e = load(path)
            problem = entry_problem(pid, e) or banned(block, pid, e)
        except (OSError, ValueError) as error:
            problem = str(error)
        if problem:
            bad += 1
            print(f"::error file={path}::{problem}")
    sys.exit(bad > 0)


def pending():
    have, block = releases(), load(ROOT / "blocklist.json")
    return [pid for pid, e in entries().items()
            if not entry_problem(pid, e) and not banned(block, pid, e) and f"{pid}-v{e['version']}" not in have]


def build(pid, out):
    """Runs the author's code (build scripts, macros): the job calling this holds no secret."""
    e = load(ROOT / "plugins" / f"{pid}.json")
    problem = entry_problem(pid, e)
    if problem:
        sys.exit(problem)
    src = Path(tempfile.mkdtemp()) / "src"
    subprocess.run(["git", "clone", "--quiet", f"https://github.com/{e['repo']}.git", str(src)], check=True)
    subprocess.run(["git", "-C", str(src), "checkout", "--quiet", e["commit"]], check=True)
    crate = src / e["dir"]
    target = Path(tempfile.mkdtemp())
    subprocess.run(["cargo", "build", "--release", "--target", "wasm32-unknown-unknown", "--target-dir", str(target)],
                   cwd=crate, check=True)
    modules = list((target / "wasm32-unknown-unknown" / "release").glob("*.wasm"))
    if len(modules) != 1 or modules[0].stat().st_size > MAX_WASM:
        sys.exit("the crate must build exactly one module of at most 8 MB")
    problem = manifest_problem(pid, e, load(crate / "plugin.json"))
    if problem:
        sys.exit(problem)
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "plugin.wasm").write_bytes(modules[0].read_bytes())
    (Path(out) / "plugin.json").write_bytes((crate / "plugin.json").read_bytes())


def sign(text):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ["HPX_PLUGINS_KEY"]))
    return key.sign(CONTEXT + text.encode()).hex()


def publish(artifacts):
    all_entries, have, block = entries(), releases(), load(ROOT / "blocklist.json")
    for pid in pending():
        e, folder = all_entries[pid], Path(artifacts) / pid
        wasm, manifest = folder / "plugin.wasm", folder / "plugin.json"
        if not wasm.is_file() or not manifest.is_file():
            print(f"::warning::{pid} was not built")
            continue
        data = wasm.read_bytes()
        problem = manifest_problem(pid, e, load(manifest))
        if problem or not data.startswith(b"\0asm") or len(data) > MAX_WASM:
            print(f"::warning::{pid}: {problem or 'not a module'}")
            continue
        run("gh", "release", "create", f"{pid}-v{e['version']}", str(wasm), str(manifest), "--repo", REPO, "--latest=false",
            "--title", f"{pid} {e['version']}", "--notes", f"Built from {e['repo']}@{e['commit']}")
    have = releases()

    plugins, blocked = [], [{"id": b.get("id", ""), "versions": b.get("versions", []), "sha256": b.get("sha256", []),
                             "reason": b.get("reason", "")} for b in block.get("plugins", [])]
    for pid, e in all_entries.items():
        release = have.get(f"{pid}-v{e['version']}")
        if banned(block, pid, e):
            if not any(b["id"] == pid for b in blocked):
                blocked.append({"id": pid, "versions": [], "sha256": [], "reason": "its author is banned"})
            continue
        if not release or entry_problem(pid, e):
            continue
        assets = {a["name"]: a for a in release["assets"]}
        if "plugin.wasm" not in assets or "plugin.json" not in assets:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            run("gh", "release", "download", release["tag_name"], "--repo", REPO, "--dir", tmp)
            data, m = (Path(tmp) / "plugin.wasm").read_bytes(), load(Path(tmp) / "plugin.json")
        if manifest_problem(pid, e, m):
            continue
        owner = e["repo"].split("/")[0]
        downloads = sum(a["download_count"] for tag, r in have.items() if re.fullmatch(re.escape(pid) + r"-v[\d.]+", tag)
                        for a in r["assets"] if a["name"] == "plugin.wasm")
        plugins.append({"id": pid, "name": m["name"], "version": e["version"], "author": owner,
                        "description": m.get("description", ""), "api": 1, "permissions": e["permissions"],
                        "url": assets["plugin.wasm"]["browser_download_url"], "sha256": hashlib.sha256(data).hexdigest(),
                        "downloads": downloads, "updated": release["published_at"][:10],
                        "official": owner.lower() == REPO.split("/")[0].lower()})
    text = json.dumps({"sequence": int(time.time()), "plugins": plugins, "blocked": blocked}, separators=(",", ":"))
    out = Path(tempfile.mkdtemp()) / "index.json"
    out.write_text(json.dumps({"index": text, "signature": sign(text)}), encoding="utf-8")
    if "catalogue" not in have:
        run("gh", "release", "create", "catalogue", "--repo", REPO, "--title", "Catalogue", "--notes", "The signed index the editor reads.")
    run("gh", "release", "upload", "catalogue", str(out), "--repo", REPO, "--clobber")
    print(f"index: {len(plugins)} plugins, {len(blocked)} bans")


def automerge(number, head):
    """Merges an update that needs no review. Reads the pull request as data only."""
    api = lambda path: json.loads(run("gh", "api", f"repos/{REPO}/{path}"))
    pull, files = api(f"pulls/{number}"), api(f"pulls/{number}/files?per_page=100")
    if pull["head"]["sha"] != head or pull["base"]["ref"] != "main" or len(files) != 1:
        return print("left to a maintainer: not a single up-to-date change of main")
    name = files[0]["filename"]
    match = re.fullmatch(r"plugins/([a-z0-9-]{1,48})\.json", name)
    if not match or files[0]["status"] != "modified":
        return print("left to a maintainer: not an update of one entry")
    pid = match[1]
    content = json.loads(run("gh", "api", f"repos/{pull['head']['repo']['full_name']}/contents/{name}?ref={head}"))
    new = json.loads(base64.b64decode(content["content"]))
    problem = update_problem(load(ROOT / name), new, pull["user"]["login"], load(ROOT / "blocklist.json"), pid)
    if problem:
        return print(f"left to a maintainer: {problem}")
    run("gh", "pr", "merge", str(number), "--repo", REPO, "--squash", "--match-head-commit", head)
    run("gh", "workflow", "run", "publish.yml", "--repo", REPO)
    print("merged")


if __name__ == "__main__":
    command, args = sys.argv[1], sys.argv[2:]
    if command == "pending":
        print(json.dumps(pending()))
    else:
        {"check": lambda: check(args), "build": lambda: build(*args), "publish": lambda: publish(*args),
         "automerge": lambda: automerge(*args)}[command]()
