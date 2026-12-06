# Frozen Spectrollay data inputs

These files are the independent embedded application's data, not a second copy of the first-party download catalog.

- Data repository: https://github.com/Spectrollay/data
- Fixed data commit: `301867321980863fd6595c1560f1d97d1a93f03c`
- Original directory: `minecraft_repository/`
- `manifest.json` records every source path, raw byte length and SHA256.
- The two `.jsonc` source names preserve upstream comments byte-for-byte; assembly publishes their original `.json` names. The browser's existing comment-removal grammar is validated without rewriting the payload.
- `education_main.json` is generated as the existing explicit `[]\n` compatibility placeholder. It does not claim collected education releases.
- `status.xml` comes only from `cloud/embedded/spectrollay-status.xml`, retaining the existing local mirror policy and notices.
- The existing checked-in component code/distribution is separately hash-bound in the manifest. The new receipt describes these tracked inputs, not a newly executed upstream build or an old first-party publication.
- `artwork/KeyArt.jpg` is the image already referenced by the embedded project's navigation page. Source: `Minecraft-Kit/mclang_cn`, fixed commit `b130a0f586849cd2fcf572625edd00cf87bd06ef`, path `KeyArt.jpg`, Git blob `dbe84997c119647e7480384294d2e236112a0c5b`.

Upstream copyright/comments and the embedded project's existing LICENSE are retained. The data repository's license endpoint returned no recognized root license; this input notice does not assign a new license or authorize changing repository visibility. This repository remains private.
