# Hammer Phoenix plugins

The workshop of the Hammer Phoenix level editor. This repository is the catalogue: the editor reads the
signed `index.json` of the [catalogue release](../../releases/tag/catalogue), and each plugin version is a
release here, built by GitHub Actions from its author's source.

## Publish a plugin

A plugin is a Rust crate compiled to WebAssembly. It can only reach the editor through the plugin API: no
files, network or programs.

1. Start from [`examples/compact-material`](examples/compact-material) in a public repository of your own,
   with `hpx_plugin = { git = "https://github.com/SpySpaille/hammer-phoenix-plugins" }`.
2. `plugin.json` gives the id (a-z, 0-9, `-`), name, version, `"api": 1` and the permissions:
   `ui.material`, `tool.material`, `map.edit`, `commands`.
3. Try it: `cargo build --release --target wasm32-unknown-unknown`, then in the editor
   **Plugins > Import a Plugin** with `plugin.json` and `plugin.wasm` (the built module) in one folder.
4. Open a pull request here adding **one file**, `plugins/<id>.json`:

```json
{
  "repo": "your-name/your-repository",
  "commit": "the full 40-character commit",
  "dir": ".",
  "version": "1.0.0",
  "permissions": ["ui.material"]
}
```

A first publication is reviewed by a maintainer. An update is merged by itself when the checks pass, you
own the repository, and it asks for no new permission. A published version never changes: publish a new one.

## Moderation

Maintainers ban a plugin, one of its versions, or an author in [`blocklist.json`](blocklist.json):

```json
{ "plugins": [{ "id": "bad-plugin", "versions": [], "reason": "why" }], "authors": ["login"] }
```

Pushing that file publishes a new index: the editor hides the plugin and stops loading it where installed.
