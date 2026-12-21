# Testing the "Exclusive For Matching Tags" feature locally

This branch adds a per-indexer **Exclusive For Matching Tags** option: when an
indexer has tags and this option enabled, series with at least one matching
tag will only ever search/grab from indexers whose tags match the series —
all untagged indexers are excluded for those series. Series without a
matching tag behave exactly as before.

This is the v4 port (based on release tag `v4.0.20.3014`) for existing v4
installs — e.g. a Synology NAS whose config folder must not be migrated to a
v5 pre-release database. The same feature on the v5 develop line lives on
branch `fm/sonarr-exclusive-x3`.

The steps below build and run this checkout in Docker with a throwaway config
volume. Verified on macOS (Apple Silicon) with Docker Desktop, including a
cross-built linux/amd64 image (see DEPLOY).

## 1. Build and run

```bash
git checkout fm/sonarr-exclusive-x3-v4
docker compose up --build -d
```

The first build takes ~10–15 minutes (NuGet restore + frontend + backend
compile). Subsequent builds are cached. Then open:

    http://localhost:8989

The container stores its config/database in the named volume
`sonarr-test-config` — it never touches a real Sonarr install.

On first launch Sonarr shows an **Authentication Required** modal. Either pick
*Forms (Login Page)* and create a throwaway login, or disable authentication
entirely for this local test instance:

```bash
docker exec sonarr-exclusive-x3-test sed -i 's|<AuthenticationMethod>Forms</AuthenticationMethod>|<AuthenticationMethod>External</AuthenticationMethod>|' /config/config.xml
docker restart sonarr-exclusive-x3-test
```

## 2. Where the setting is

1. **Settings → Indexers** → add an indexer (or edit an existing one).
2. In the indexer modal, below **Tags**, there is a new checkbox:
   **Exclusive For Matching Tags** — "Series with at least one matching tag
   will only use indexers whose tags match the series; all other indexers are
   excluded for those series."

## 3. Seeing the filtering work

Setup (mirrors the PT-BR / dual-audio use case):

1. Create a tag, e.g. `pt-br` (Settings → Tags, or just type it on the
   indexer below).
2. On your PT-BR indexer: add the `pt-br` tag AND tick
   **Exclusive For Matching Tags**. Leave your other indexers untagged.
3. On a test series (Series → Edit), add the `pt-br` tag.

Observe:

- **Interactive search** (series page → magnifying glass → Interactive
  Search): only results from the tagged indexer appear; untagged indexers are
  not queried at all. The log (System → Logs) shows
  `Searching indexers for ... 1 active indexers`.
- **Automatic search**: same filtering — trigger with the series' Search
  button (or episode/season search buttons).
- **RSS sync**: releases for that series coming from any other indexer are
  rejected with "Series is restricted to indexers with matching tags by an
  exclusive indexer" (visible in debug logs / release rejection reasons).
- A series **without** the tag still searches all indexers as before, and
  unticking the checkbox restores today's behavior everywhere.

## 4. Cleanup

```bash
docker compose down -v            # stop and delete the throwaway config volume
docker rmi sonarr-exclusive-x3-test  # optional: remove the image
docker image prune                # optional: drop dangling build layers
```

## Alternative: run from source (no Docker)

Requires the .NET SDK version from `global.json` (6.0.405) and Node 20+ with
yarn.

```bash
yarn install --frozen-lockfile && yarn build          # frontend -> _output/UI
dotnet build src/Sonarr.sln                           # backend  -> _output/net6.0
mkdir -p /tmp/sonarr-test-data
_output/net6.0/Sonarr -nobrowser -data=/tmp/sonarr-test-data
```

Open http://localhost:8989 (default port). Cleanup: Ctrl-C and
`rm -rf /tmp/sonarr-test-data`.

## DEPLOY: build a Synology-ready image from this branch

These are the exact commands used to produce the `docker save` tarball of this
branch that can be loaded on a Synology NAS (DSM 7 / Container Manager or the
`docker` CLI over SSH). Nothing is pushed to any registry. The image layout
matches the official Sonarr / linuxserver images where it matters: web UI on
**port 8989**, all app state (database, settings) under **/config**, so an
existing v4 config folder from an official/linuxserver container can be reused
as-is.

Run from the repo root on a machine with Docker (Docker Desktop's buildx is
fine; the amd64 leg is cross-built through QEMU, so expect the first build to
take a while):

```bash
docker buildx build --platform linux/amd64 --output type=docker,dest=sonarr-amd64.tar .
docker buildx build --platform linux/arm64 --output type=docker,dest=sonarr-arm64.tar .
python3 make-legacy-tar.py sonarr-exclusive-x3-docker.tar \
  sonarr-exclusive-x3:amd64 sonarr-amd64.tar \
  sonarr-exclusive-x3:arm64 sonarr-arm64.tar
```

Why the last step: Synology's Container Manager runs Docker Engine **20.10**,
whose `docker load` only accepts the classic (legacy) `docker save` tar format.
Modern Docker Desktop (containerd image store) and buildx's `type=docker`
exporter emit OCI-layout tars instead, which 20.10 cannot load.
`make-legacy-tar.py` converts the per-arch export tars into one legacy-format
tar (uncompressed `layer.tar` dirs + `manifest.json`, with every layer digest
verified against the image config's `rootfs.diff_ids`). The resulting tarball
was verified to load and run on Docker Engine 20.10.24 and also loads fine on
current Docker. If your docker daemon still uses the classic image store
(`docker info` shows no containerd snapshotter), a plain
`docker save sonarr-exclusive-x3:amd64 sonarr-exclusive-x3:arm64 -o file.tar`
produces the same legacy format directly and you can skip the script.

Copy `sonarr-exclusive-x3-docker.tar` to the NAS (e.g. via SMB/SCP into
`/volume1/docker/`), then on the NAS:

```bash
docker load -i /volume1/docker/sonarr-exclusive-x3-docker.tar
docker run -d \
  --name sonarr \
  --restart unless-stopped \
  -p 8989:8989 \
  -v /volume1/docker/sonarr:/config \
  -v /volume1/media/tv:/tv \
  -v /volume1/media/downloads:/downloads \
  sonarr-exclusive-x3:amd64
```

- Use `sonarr-exclusive-x3:amd64` on Intel-based Synology models, or
  `sonarr-exclusive-x3:arm64` on ARM models.
- Mount the same host folders at the **same container paths** your current
  Sonarr container uses (commonly `/tv` + `/downloads` for the linuxserver
  image — adjust the `-v` lines accordingly). Path settings live in the
  config database, so identical mount points keep them valid.
- Point `/config` at your existing v4 config folder (e.g.
  `/volume1/docker/sonarr`) to upgrade an existing install in place: on first
  start the `ExclusiveForTags` column is added by migration 218 — everything
  else stays on the v4 schema your NAS already runs, so the folder remains
  compatible with the official v4 image if you roll back. The container runs
  as root, so it can read/write a config folder previously owned by a
  PUID/PGID user. **Back up the config folder first.**
- To roll back, stop/remove this container and start the official v4 image
  with the same `-v /config` and port arguments; the v4 config folder stays
  usable.
- UI: `http://<nas-ip>:8989` — identical to any Sonarr install.

In DSM's Container Manager GUI the same steps are: copy the tarball over,
Project/Container → Import → pick the loaded image `sonarr-exclusive-x3` (tag
`amd64`), port 8989, and add the same folder mounts for `/config`, `/tv`,
`/downloads`.
