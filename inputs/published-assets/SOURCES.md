# Immutable historical CSS/JS paths

`manifest.json` binds the prior successful publication `eb32aa24c9f9683cf25c7ca5e8356889c0a19be1` to 43 `(site,path)` CSS/JS URLs. The corresponding 24 unique Git blobs are stored in `blobs/*.txt` with exact byte length, Git blob and SHA256 checks. Assembly copies their raw bytes to the old public paths without overwriting different current output.

These inputs preserve immutable asset URLs for old browser/cache/bookmark consumers. They do not include old HTML, a source catalog or a server snapshot. Current pages are still generated from versioned JSON and current renderer sources. An asset collision or missing/different byte blocks acceptance. Original code/comment notices remain in each blob; no new license or public visibility is implied.
