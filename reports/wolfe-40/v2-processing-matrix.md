# WOLFE-40 v2 目录处理矩阵（实测）

- revision：`c659616185d77e6f9d864ab51c98ff7439f9189e27ad9e97e4503f53dc104a43`
- 分片/载荷文件合计：**385** 个，序列化 **837.9 MiB**

## 平台命名空间

| namespace | 记录 | series/major | parts | 体积 | 读取接口 |
| --- | ---: | ---: | ---: | ---: | --- |
| platform/android | 1388 | 63 | 68 | 277.0 MiB | `summary/list_series/iter_versions/version/resolve_route` |
| platform/edu_uwp | 67 | 17 | 17 | 1.8 MiB | `summary/list_series/iter_versions/version/resolve_route` |
| platform/edu_win32 | 87 | 14 | 14 | 1.5 MiB | `summary/list_series/iter_versions/version/resolve_route` |
| platform/ios | 267 | 58 | 58 | 10.5 MiB | `summary/list_series/iter_versions/version/resolve_route` |
| platform/java | 1133 | 54 | 54 | 29.6 MiB | `summary/list_series/iter_versions/version/resolve_route` |
| platform/stardew | 98 | 1 | 1 | 578 KiB | `summary/list_series/iter_versions/version/resolve_route` |
| platform/windows | 1202 | 66 | 67 | 91.7 MiB | `summary/list_series/iter_versions/version/resolve_route` |

## 共享载荷

| namespace | 记录 | parts | 体积 | 读取接口 |
| --- | ---: | ---: | ---: | --- |
| payload/ancillary-catalog.json | 46412 | 3 | 36.1 MiB | `payload_item/iter_payload/payload_view` |
| payload/atomlib.json | 1 | 1 | 50 KiB | `small_payload` |
| payload/catalog-policy.json | 1 | 1 | 0 KiB | `small_payload` |
| payload/catalog.json | 1 | 1 | 31 KiB | `small_payload` |
| payload/catpan_stats.json | 1 | 1 | 4 KiB | `small_payload` |
| payload/compatibility.json | 3955 | 1 | 9.8 MiB | `payload_item/iter_payload` |
| payload/download_file_metadata.coverage.json | 1 | 1 | 3 KiB | `small_payload` |
| payload/download_file_metadata.json | 45431 | 3 | 36.4 MiB | `payload_item/iter_payload/payload_view` |
| payload/download_file_metadata.progress.json | 1 | 1 | 2 KiB | `small_payload` |
| payload/download_file_metadata.status.json | 1 | 1 | 2 KiB | `small_payload` |
| payload/editorial-content.json | 3718 | 4 | 56.4 MiB | `payload_item/iter_payload` |
| payload/editorial-links.json | 1 | 1 | 353 KiB | `small_payload` |
| payload/editorial-templates.json | 1 | 1 | 187 KiB | `small_payload` |
| payload/game_history.json | 1 | 1 | 78 KiB | `small_payload` |
| payload/history-media.android.json | 44 | 1 | 21 KiB | `payload_item/iter_payload` |
| payload/history-media.edu_uwp.json | 20 | 1 | 10 KiB | `payload_item/iter_payload` |
| payload/history-media.edu_win32.json | 16 | 1 | 7 KiB | `payload_item/iter_payload` |
| payload/history-media.ios.json | 43 | 1 | 18 KiB | `payload_item/iter_payload` |
| payload/history-media.java.json | 50 | 1 | 19 KiB | `payload_item/iter_payload` |
| payload/history-media.stardew.json | 2 | 1 | 1 KiB | `payload_item/iter_payload` |
| payload/history-media.windows.json | 46 | 1 | 20 KiB | `payload_item/iter_payload` |
| payload/java_archive_groups.json | 1 | 1 | 158 KiB | `small_payload` |
| payload/latest-projections.json | 7 | 1 | 685 KiB | `payload_item/iter_payload` |
| payload/latest_releases.json | 1 | 1 | 3 KiB | `small_payload` |
| payload/launchers-effective.json | 1 | 1 | 227 KiB | `small_payload` |
| payload/launchers.json | 1 | 1 | 49 KiB | `small_payload` |
| payload/launchers_extra.json | 1 | 1 | 185 KiB | `small_payload` |
| payload/launchers_policy.json | 1 | 1 | 1 KiB | `small_payload` |
| payload/legacy_download_routes.json | 1 | 1 | 1 KiB | `small_payload` |
| payload/listings.android.json | 41 | 1 | 200 KiB | `payload_item/iter_payload` |
| payload/listings.edu_uwp.json | 15 | 1 | 11 KiB | `payload_item/iter_payload` |
| payload/listings.edu_win32.json | 12 | 1 | 14 KiB | `payload_item/iter_payload` |
| payload/listings.ios.json | 38 | 1 | 41 KiB | `payload_item/iter_payload` |
| payload/listings.java.json | 29 | 1 | 184 KiB | `payload_item/iter_payload` |
| payload/listings.stardew.json | 1 | 1 | 16 KiB | `payload_item/iter_payload` |
| payload/listings.windows.json | 43 | 1 | 184 KiB | `payload_item/iter_payload` |
| payload/logos.json | 1 | 1 | 3 KiB | `small_payload` |
| payload/mcappx_landing.json | 1 | 1 | 253 KiB | `small_payload` |
| payload/mcdl_file_identities.json | 1 | 1 | 392 KiB | `small_payload` |
| payload/mcdwei-coverage.json | 1 | 1 | 280 KiB | `small_payload` |
| payload/mcdwei.json | 3527 | 1 | 3.5 MiB | `payload_item/iter_payload/payload_view` |
| payload/platform-evidence.android.json | 9537 | 1 | 9.7 MiB | `payload_item/iter_payload/payload_view` |
| payload/platform-evidence.edu_uwp.json | 1 | 1 | 0 KiB | `payload_item/iter_payload/payload_view` |
| payload/platform-evidence.edu_win32.json | 1 | 1 | 0 KiB | `payload_item/iter_payload/payload_view` |
| payload/platform-evidence.ios.json | 1092 | 1 | 1.1 MiB | `payload_item/iter_payload/payload_view` |
| payload/platform-evidence.java.json | 1 | 1 | 0 KiB | `payload_item/iter_payload/payload_view` |
| payload/platform-evidence.stardew.json | 1 | 1 | 0 KiB | `payload_item/iter_payload/payload_view` |
| payload/platform-evidence.windows.json | 186 | 1 | 526 KiB | `payload_item/iter_payload/payload_view` |
| payload/published-routes.json | 1 | 1 | 194 KiB | `small_payload` |
| payload/release_identity_entries.json | 2823 | 1 | 1.1 MiB | `payload_item/iter_payload/payload_view` |
| payload/release_relations.json | 305 | 1 | 3.6 MiB | `payload_item/iter_payload/payload_view` |
| payload/render-contract.json | 148334 | 10 | 154.6 MiB | `payload_item/iter_payload/payload_view` |
| payload/repair-report.json | 46635 | 3 | 42.0 MiB | `payload_item/iter_payload/payload_view` |
| payload/resources.json | 8301 | 1 | 7.5 MiB | `payload_item/iter_payload/payload_view` |
| payload/route-aliases.json | 1 | 1 | 6 KiB | `small_payload` |
| payload/routes.android.json | 1390 | 1 | 204 KiB | `payload_item/iter_payload` |
| payload/routes.edu_uwp.json | 67 | 1 | 10 KiB | `payload_item/iter_payload` |
| payload/routes.edu_win32.json | 87 | 1 | 13 KiB | `payload_item/iter_payload` |
| payload/routes.ios.json | 267 | 1 | 37 KiB | `payload_item/iter_payload` |
| payload/routes.java.json | 1133 | 1 | 167 KiB | `payload_item/iter_payload` |
| payload/routes.stardew.json | 98 | 1 | 14 KiB | `payload_item/iter_payload` |
| payload/routes.windows.json | 1202 | 1 | 176 KiB | `payload_item/iter_payload` |
| payload/search-projections.json | 470 | 1 | 75 KiB | `payload_item/iter_payload` |
| payload/server.json | 15471 | 2 | 24.8 MiB | `payload_item/iter_payload/payload_view` |
| payload/source-registry.json | 1 | 1 | 3 KiB | `small_payload` |
| payload/source_contract.json | 9124 | 1 | 6.9 MiB | `payload_item/iter_payload/payload_view` |
| payload/spectro_platforms.json | 1 | 1 | 1 KiB | `small_payload` |
| payload/update_names.json | 1 | 1 | 1 KiB | `small_payload` |
| payload/wiki-lookup.json | 5626 | 1 | 391 KiB | `payload_item/iter_payload` |
| payload/wiki_article_bindings.json | 1 | 1 | 7 KiB | `small_payload` |
| payload/wiki_artwork.json | 1 | 1 | 492 KiB | `small_payload` |
| payload/wiki_changelog.json | 1735 | 1 | 1.4 MiB | `payload_item/iter_payload/payload_view` |
| payload/wiki_channels.json | 1 | 1 | 8 KiB | `small_payload` |
| payload/wiki_content.json | 32861 | 2 | 18.1 MiB | `payload_item/iter_payload/payload_view` |
| payload/wiki_content_retry.json | 1 | 1 | 8 KiB | `small_payload` |
| payload/wiki_dates.json | 1 | 1 | 87 KiB | `small_payload` |
| payload/wiki_dev.json | 1 | 1 | 34 KiB | `small_payload` |
| payload/wiki_history.json | 1 | 1 | 52 KiB | `small_payload` |
| payload/wiki_identity_bindings.json | 182 | 1 | 526 KiB | `payload_item/iter_payload/payload_view` |
| payload/wiki_identity_provenance.json | 1 | 1 | 2 KiB | `small_payload` |
| payload/wiki_pages.json | 1 | 1 | 325 KiB | `small_payload` |
| payload/wiki_record_dates.json | 1 | 1 | 18 KiB | `small_payload` |
| payload/wiki_release_builds.json | 1 | 1 | 34 KiB | `small_payload` |
| payload/wiki_update_links.json | 1 | 1 | 66 KiB | `small_payload` |
| payload/wiki_version_images.json | 1952 | 1 | 4.2 MiB | `payload_item/iter_payload/payload_view` |
| payload/wolfe_mirrors.json | 1 | 1 | 1.2 MiB | `small_payload` |
