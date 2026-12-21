#!/usr/bin/env python3
"""Convert buildx `type=docker` OCI-layout export tars into one legacy
`docker save`-format tar that Docker Engine 20.10 (Synology Container Manager)
can `docker load`.

Usage: make-legacy-tar.py <out.tar> <tag> <in.tar> [<tag> <in.tar> ...]

Each input tar is a single-platform OCI layout (index.json + manifest.json +
blobs/sha256/...). The output is the legacy format: root manifest.json with
per-image entries {Config, RepoTags, Layers}, <config_digest>.json config
files, and <diff_id>/layer.tar (uncompressed) layer dirs, exactly the shape
`docker save` writes on a classic-store daemon.
"""

import gzip
import hashlib
import io
import json
import sys
import tarfile


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def convert_one(in_tar_path: str, tag: str):
    tf = tarfile.open(in_tar_path, "r")
    try:
        manifest = json.load(tf.extractfile("manifest.json"))
        if len(manifest) != 1:
            raise SystemExit(f"{in_tar_path}: expected 1 manifest entry, got {len(manifest)}")
        entry = manifest[0]
        config_path = entry["Config"]
        layer_paths = entry["Layers"]

        config_bytes = tf.extractfile(config_path).read()
        config = json.loads(config_bytes)
        diff_ids = config["rootfs"]["diff_ids"]
        if len(diff_ids) != len(layer_paths):
            raise SystemExit(
                f"{in_tar_path}: layer count {len(layer_paths)} != diff_ids {len(diff_ids)}"
            )

        config_digest = sha256_hex(config_bytes)

        layers = []  # (tar_member_name, uncompressed_bytes)
        for i, (blob_path, diff_id) in enumerate(zip(layer_paths, diff_ids)):
            raw = tf.extractfile(blob_path).read()
            # Layer blobs are stored gzipped; accept either form.
            if raw[:2] == b"\x1f\x8b":
                data = gzip.decompress(raw)
            else:
                data = raw
            actual = sha256_hex(data)
            expected = diff_id.split(":", 1)[1]
            if actual != expected:
                raise SystemExit(
                    f"{in_tar_path}: layer {i} digest mismatch: {actual} != {expected}"
                )
            layers.append((f"{expected}/layer.tar", data))
            print(f"  layer {i}: {expected[:12]} ok ({len(data)} bytes)")

        return {
            "config_name": f"{config_digest}.json",
            "config_bytes": config_bytes,
            "layers": layers,
            "repo_tag": tag,
        }
    finally:
        tf.close()


def main() -> None:
    if len(sys.argv) < 4 or len(sys.argv) % 2 != 0:
        raise SystemExit(__doc__)

    out_path = sys.argv[1]
    pairs = [(sys.argv[i], sys.argv[i + 1]) for i in range(2, len(sys.argv), 2)]

    images = []
    for tag, in_tar in pairs:
        print(f"[convert] {in_tar} -> tag {tag}")
        images.append(convert_one(in_tar, tag))

    manifest_entries = []
    with tarfile.open(out_path, "w", format=tarfile.GNU_FORMAT) as out:
        for image in images:
            # Config JSON at root, named by its sha256 (legacy convention).
            info = tarfile.TarInfo(image["config_name"])
            info.size = len(image["config_bytes"])
            info.mtime = 0
            out.addfile(info, io.BytesIO(image["config_bytes"]))

            # Layer dirs: <diff_id>/layer.tar, uncompressed.
            for name, data in image["layers"]:
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mtime = 0
                info.mode = 0o644
                out.addfile(info, io.BytesIO(data))

            manifest_entries.append(
                {
                    "Config": image["config_name"],
                    "RepoTags": [image["repo_tag"]],
                    "Layers": [name for name, _ in image["layers"]],
                }
            )

        manifest_bytes = json.dumps(manifest_entries, indent=2).encode() + b"\n"
        info = tarfile.TarInfo("manifest.json")
        info.size = len(manifest_bytes)
        info.mtime = 0
        out.addfile(info, io.BytesIO(manifest_bytes))

    print(f"[done] wrote {out_path} with {len(manifest_entries)} images")


if __name__ == "__main__":
    main()
