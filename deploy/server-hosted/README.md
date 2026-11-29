# Server-hosted Minecraft deployment

## Current target: MC38

Deploy and build on `38.76.197.147` (`ser263687748747.local`), not the former
HK-A host. GitHub remains source/data storage; Actions and Pages are not
production dependencies. The `/data/minecraft-server` layout below is retained.
The new host uses system nginx and the MC-only `/etc/nginx/conf.d/30-mc38.conf`.
`8897` serves the verified local publication, `8898` owns the migrated counter,
and the dedicated MC GitHub API uses `8942` so the fleet's `8932` remains separate.
Old fleet proxies may forward counter traffic to the new canonical database;
never start a second writer or overwrite a live SQLite database.

The primary uses the dedicated `cf-origin-mc.wolfeovo.top` origin. Do not repoint
shared `cf-origin-www` DNS. The independent backup A record points at MC38.
Both domains retain their paths, APIs and sealed files. `/__ts/*` stays 404;
the former human-verification gate must not be reinstalled.

Install `minecraft-build@.service` for future bounded builds. Use a fresh numeric
run checkout and `build.env` containing `MC_BUILD_STATE`, `MC_BUILD_SHA256`,
`MC_BUILD_BASE` and `MC_BUILD_MODE`. Admission requires `MC_SERVER_BUILD=mc38`,
the fixed hostname and the run-private source path; environment overrides cannot
admit the controller or old host. The builder never publishes on its own.

A host migration may transfer an already audited immutable publication after
checking every archive and file SHA. This is not a fresh upstream collection or
a new full build on the destination: preserve the original producer identity
and perform new target-specific local, API, TLS and public-browser acceptance.
Private TLS keys, GitHub credentials and counter state never enter Git history.
Existing ACME deploy hooks distribute renewed certificates to the MC38 vhosts,
verify key/certificate identity and reload the actual listener owner.

Earlier HK-A layout notes below describe the predecessor, not permission to
publish there or re-enable Pages synchronization.

This directory contains the server-side deployment assets for the selected architecture:

- GitHub stores source, structured catalog data, public inputs, and deployment code.
- MC38 performs the source refresh/build and serves the generated MC tree.
- Existing counter, GitHub API proxy, and embedded-source backends remain separate services.

## Current migration boundary

The build entry and installer are separate. A successful build never changes DNS,
the serving pointer, or an existing service. Cutover uses the exact audited
candidate, the current publication manifest and an atomic pointer swap.

The live MC policy no longer has entry/download human verification. Preserve the
existing public APIs, private/no-store responses and shared font exceptions;
do not reinstall the older gate includes or inject the retired modal scripts.

## Intended host layout

```text
/data/minecraft-site/             Git checkout and immutable source
/data/minecraft-sources/          mutable source/cache/state
/data/minecraft-builds/           candidate and rollback artifacts
/opt/1panel/www/sites/mc.wolfeovo.top/index/  published static tree
/data/minecraft-backend/          existing runtime backends
```

The first production implementation must keep the following private:

- GitHub read/write credential used only by the deployment worker
- source-state cache and provider credentials
- download counter database
- gate configuration and HMAC/Siteverify secrets

Do not put credentials in GitHub, generated HTML, release assets, shell arguments, or logs.

## Build contract

A server build must run in a dedicated Python 3.12 environment, under a dedicated service user, with `MINECRAFT_DATA` pointing to the source-state directory and a private counts database. It must produce a fresh candidate outside the live root, run the source/catalog/editorial/edge checks, compare the candidate against the previous publication, and atomically promote only after all checks pass.

Run the build in a systemd cgroup-v2 service with `Delegate=yes` and `KillMode=control-group`. Each stage gets a child cgroup; timeout or normal exit kills and reaps all stage descendants, including processes that start a new session, before releasing the build lock. The builder refuses to start if delegation is unavailable.

The existing GitHub build remains the reference implementation until the server runner reproduces its acceptance contract. A successful checkout or local render is not a deployment.

## Cutover contract

1. Snapshot the live proxy configuration, current public publication identity, backend unit files, and mutable state.
2. Create a fresh server candidate from GitHub; do not reuse the Pages artifact as a server build input.
3. Verify the complete candidate, its required routes/assets and its local transport before touching the active root.
4. Promote with an atomic directory swap while retaining the old root for rollback.
5. Verify `mc.wolfeovo.top` and `mc.wolfe.tw.kg` anonymously, including all required APIs, search, Java, embedded routes and four viewport widths. Retired `/__ts/*` endpoints must not be restored.
6. Only after readback and explicit approval may the Pages/relay path be retired.

## Rollback

Rollback is a pointer swap to the prior immutable publication. It must not regenerate data or alter the gate/counter databases. Keep at least one verified prior root until the replacement has passed observation.

## Isolated local transport

`minecraft-local-static.service` serves only the verified local publication on
`127.0.0.1:8897`, using `services/github_relay/server.py` in local mode. The existing
8899 GitHub relay and the 8898/8932 API services stay unchanged. Only the two MC
vhosts and their MC-only embedded-static include move to 8897; game/svdl do not
change. Each request pins the resolved immutable release so a pointer swap cannot
combine an old manifest with a new file. Local responses identify themselves with
`X-MC-Hosting: mc38-local-publication` with the installed MC38 service.

`cloud/server_candidate.py stage/promote --hardlink` may be used only on one
filesystem after generation/assembly has finished. It preserves full digest,
transaction, route and stale-base validation but avoids copying the same immutable
tree repeatedly. Never edit a source/staged release after sharing its inodes.
