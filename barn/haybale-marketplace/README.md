# Marketplace

<!-- marketstall:share-url:start -->
*Subscribe URL not yet published — run `haywire share --save`.*
<!-- marketstall:share-url:end -->

Library installer + browser editors

## Settings
- **Marketplace** — How libraries are installed

## Farmhands
- **Dry-run install** — Resolve what an install would remove/upgrade, without installing (informational valve).
- **Find nodes** — Find nodes in installed and available libraries by words, ports and library.
- **Get library docs** — Docs for an installed library (OVERVIEW/QUICKREF/README, or its notes page) or an available one.
- **Install library** — Install a library via uv pip (streams progress). Destructive: changes the venv. Run haybale-marketplace_dry_run_install first.
- **List available** — Merged AVAILABLE catalog (not-installed libraries) from the marketplace cache.
- **Refresh catalog** — Re-fetch all subscribed markets/stalls (network; rewrites the project cache).
- **Uninstall library** — Uninstall an installed library via uv pip (streams progress). Destructive.

## States
- **Library Manager State** — Publishes the LibraryManager for editor consumption.
- **Marketplace State** — Owns marketplace orchestration for the studio library.

## Panels
- **Marketplace** — How libraries are installed: which PyTorch build they fetch.

## Editors
- **Library Detail** — Detailed information for the selected library.
- **Marketplace** — Searchable list of installed and available libraries.
