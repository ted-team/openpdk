# `mini` Source Distribution and Standalone Rebuild

The original SDK, documentation, and all bundled PDKs (`mini`, `mock180`, `mock130`, `mock90`, `mock65`, `mock40`, `mock28`) are released under the [MIT License](../LICENSE). Retain copyright and license notices when copying or redistributing. Commercial EDA tools, Cadence `basic`, and third-party dependencies remain subject to their respective licenses.

All nodes are distributed with the repository. The standalone ZIP packaging and installation commands below apply exclusively to `mini`, which uses original synthetic parameters not calibrated to any foundry process.

## Creating and Rebuilding Locally

Run from a trusted SDK project root. Choose a fresh destination path; `package` replaces an existing ZIP of the same name. The installation destination must be absent or an empty directory.

```bash
state=$(python3 -m sdk paths mini)
python3 -m sdk package mini "$state/mini-source.zip"
sha256sum "$state/mini-source.zip"
python3 -m sdk install "$state/mini-source.zip" "$state/clean-mini"
cd "$state/clean-mini"
python3 -m sdk reproduce mini
python3 -m sdk doc mini --check
python3 -m sdk package mini ../rebuilt.zip
cmp ../mini-source.zip ../rebuilt.zip
```

`install` never imports or executes code from the archive. Only run builds or tests inside the unpacked tree after verifying the archive comes from a trusted source and matches its expected SHA-256 digest. The embedded `SHA256SUMS` detects corruption but does not prove publisher identity. To run the full acceptance gate in a local EDA environment, execute `tools/accept-pdk.sh mini` from the installed root. External tools and licenses must be configured separately.

## Installing from Source into a Design Workspace

Under `pdks/mini/`, the source ZIP includes `oa/` (`cds.lib`, `display.drf`, `techfile`, `mapfile`, `models/`, `skill/`, `Calibre/`, and `mini/libInit.il`), `ted/` (full TED TPDK artifacts), and `qa/`. Pre-compiled binary OA databases are produced only in a local delivery tree. After installing from source, run the command below from the installed root; its last printed line is the relocatable runtime library directory:

```bash
python3 -m sdk deliver mini --oa
```

Copy that entire runtime directory to your chosen location and `INCLUDE` its `oa/cds.lib` from your design workspace's `cds.lib`. `oa/mini/libInit.il` automatically loads display resources relative to the library path. For Spectre, include `oa/models/spectre/tt.scs` while keeping the sibling `tt.sp` alongside it. Close open libraries before switching versions and updating `INCLUDE` to avoid duplicate definitions; remove the `INCLUDE` line to detach.

`deliver` exports the device library and portable contents of [qa/](../pdks/mini/qa/README.md), while the SDK itself remains in the source tree. Keep the directory name `mini` and all relative paths intact, and run QA from the relocated delivery directory by pointing `--sdk` to the matching installed SDK root:

```bash
python3 qa/run.py --sdk /path/to/openpdk --list
python3 qa/run.py --sdk /path/to/openpdk
```

The entrypoint verifies bundled QA files and kit sources file-by-file. During execution it first checks the relocated Spectre models and existing OA library, then runs the full flow using the matching SDK. Logs, raw simulation outputs, generated OA test libraries, and pass records stay in the local workspace state directory.

When building OA (`--oa`), `deliver` also copies required files into an isolated workspace and launches a separate Virtuoso process to verify display packets, PCells, CDF, and all symbol/stop views. See [mini Rebuild Guide](../pdks/mini/README.md).

The five-transistor OTA test library and GDS are rebuilt locally by the scripts under [qa/e2e/ota5t](../pdks/mini/qa/e2e/ota5t/README.md). Even with `deliver mini --oa`, only the technology/device library is pre-compiled. To run the OTA benchmark standalone inside a relocated delivery tree, set `OPENPDK_SDK=/path/to/openpdk python3 qa/e2e/ota5t/verify.py`.

## Review Rules

- [provenance.json](../pdks/mini/provenance.json) records the MIT declaration for the synthetic definition and the SHA-256 of `pdk.json`. Per-module origins appear in each module's `source` field. All remaining allowed source, test, script, and manual assets are listed explicitly by filename. The archive also includes `provenance.json` and the generated `SHA256SUMS`; the returned `files` count excludes `SHA256SUMS`.
- [distribution.py](../sdk/distribution.py) pins the provenance manifest and license digests. When adding or editing requests, independently review origin, ownership, and redistribution terms before updating the manifest and policy hash. Never auto-resign untrusted inputs. New SDK modules, unit tests, or manual assets must also be reviewed and registered.
- Source and manual assets are whitelisted by path; content edits still require human review. The packager blocks common local absolute paths, private key markers, and binary/non-UTF-8 content in text files, but cannot automatically judge third-party snippets, confidential data, or licensing status. Review diffs and checksums before release.
- The archive includes only files needed for rebuild and testing: sources, bundled QA, and manual assets. Top-level README, `docs/`, verified snapshots, other nodes, OA binary databases, GDS files, temporary logs, and local configuration are excluded. Tool invocation wrappers and interface names are retained.
- Archives are deterministic: sorted paths, fixed timestamps and permissions, `ZIP_STORED`. Before extraction, `install` checks archive size, exact member set, entry types, permissions, and checksums, staging files in a fresh directory before atomically moving them into place. Symlinks are never copied and no install hooks are executed.
- Local build and acceptance do not constitute a public release.
