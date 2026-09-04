#!/bin/sh
# Build pinned Bocfel+RemGlk and Glulxe+RemGlk binaries under ignored build/.

set -eu

REMGLK_TAG=remglk-0.3.2
GLULXE_TAG=glulxe-0.6.1
BOCFEL_VERSION=2.5
BOCFEL_SHA256=ed89e99873e322a16044257519e2d6f1f7a4e441bd78f1239baa35815e2f3cdb

PROJECT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
BUILD_ROOT=${HEGELPLAYER_REMGLK_BUILD_ROOT:-"$PROJECT_ROOT/build/remglk-stack"}
SOURCE_ROOT="$BUILD_ROOT/src"
DOWNLOAD_ROOT="$BUILD_ROOT/downloads"
BIN_ROOT="$BUILD_ROOT/bin"
REMGLK_SOURCE="$SOURCE_ROOT/remglk"
GLULXE_SOURCE="$SOURCE_ROOT/glulxe"
BOCFEL_SOURCE="$SOURCE_ROOT/bocfel-$BOCFEL_VERSION"
BOCFEL_ARCHIVE="$DOWNLOAD_ROOT/bocfel-$BOCFEL_VERSION.tar.gz"

for tool in git curl make cc c++ tar shasum install; do
    command -v "$tool" >/dev/null 2>&1 || {
        echo "bootstrap_remglk: required tool not found: $tool" >&2
        exit 1
    }
done

mkdir -p "$SOURCE_ROOT" "$DOWNLOAD_ROOT" "$BIN_ROOT"

clone_tag() {
    repository=$1
    tag=$2
    destination=$3
    if [ ! -d "$destination/.git" ]; then
        git clone --depth 1 --branch "$tag" "$repository" "$destination"
        return
    fi
    current_tag=$(git -C "$destination" describe --tags --exact-match 2>/dev/null || true)
    dirty=$(git -C "$destination" status --porcelain)
    if [ "$current_tag" != "$tag" ] || [ -n "$dirty" ]; then
        echo "bootstrap_remglk: existing source is not a clean $tag checkout: $destination" >&2
        echo "Move that ignored directory aside and run this script again." >&2
        exit 1
    fi
}

clone_tag https://github.com/erkyrath/remglk.git "$REMGLK_TAG" "$REMGLK_SOURCE"
clone_tag https://github.com/erkyrath/glulxe.git "$GLULXE_TAG" "$GLULXE_SOURCE"

if [ ! -f "$BOCFEL_ARCHIVE" ]; then
    curl -L --fail --show-error \
        "https://cspiegel.github.io/bocfel/downloads/bocfel-$BOCFEL_VERSION.tar.gz" \
        -o "$BOCFEL_ARCHIVE"
fi
actual_sha256=$(shasum -a 256 "$BOCFEL_ARCHIVE" | awk '{print $1}')
if [ "$actual_sha256" != "$BOCFEL_SHA256" ]; then
    echo "bootstrap_remglk: Bocfel archive checksum mismatch" >&2
    echo "expected $BOCFEL_SHA256" >&2
    echo "actual   $actual_sha256" >&2
    exit 1
fi
if [ ! -d "$BOCFEL_SOURCE" ]; then
    tar -xzf "$BOCFEL_ARCHIVE" -C "$SOURCE_ROOT"
fi

make -C "$REMGLK_SOURCE"

if [ ! -e "$BOCFEL_SOURCE/remglk" ]; then
    ln -s "$REMGLK_SOURCE" "$BOCFEL_SOURCE/remglk"
fi
if [ ! -f "$BOCFEL_SOURCE/remglk/Make.remglk" ]; then
    echo "bootstrap_remglk: Bocfel's remglk link does not point to a built RemGlk tree" >&2
    exit 1
fi
make -C "$BOCFEL_SOURCE" GLK=remglk PLATFORM=unix

make -C "$GLULXE_SOURCE" \
    GLKINCLUDEDIR="$REMGLK_SOURCE" \
    GLKLIBDIR="$REMGLK_SOURCE" \
    GLKMAKEFILE=Make.remglk \
    OPTIONS="-O2 -Wall -Wmissing-prototypes -Wno-unused -DOS_MAC" \
    glulxe

install -m 755 "$BOCFEL_SOURCE/bocfel" "$BIN_ROOT/bocfel"
install -m 755 "$GLULXE_SOURCE/glulxe" "$BIN_ROOT/glulxe"

REMGLK_COMMIT=$(git -C "$REMGLK_SOURCE" rev-parse HEAD)
GLULXE_COMMIT=$(git -C "$GLULXE_SOURCE" rev-parse HEAD)
BOCFEL_EXECUTABLE_SHA256=$(shasum -a 256 "$BIN_ROOT/bocfel" | awk '{print $1}')
GLULXE_EXECUTABLE_SHA256=$(shasum -a 256 "$BIN_ROOT/glulxe" | awk '{print $1}')
cat > "$BUILD_ROOT/build-manifest.json" <<EOF
{
  "schema_version": 1,
  "components": {
    "remglk": {
      "name": "RemGlk",
      "version": "0.3.2",
      "tag": "$REMGLK_TAG",
      "repository": "https://github.com/erkyrath/remglk.git",
      "source_commit": "$REMGLK_COMMIT"
    },
    "bocfel": {
      "name": "Bocfel",
      "version": "$BOCFEL_VERSION",
      "source_url": "https://cspiegel.github.io/bocfel/downloads/bocfel-$BOCFEL_VERSION.tar.gz",
      "source_archive_sha256": "$BOCFEL_SHA256",
      "executable_sha256": "$BOCFEL_EXECUTABLE_SHA256"
    },
    "glulxe": {
      "name": "Glulxe",
      "version": "0.6.1",
      "tag": "$GLULXE_TAG",
      "repository": "https://github.com/erkyrath/glulxe.git",
      "source_commit": "$GLULXE_COMMIT",
      "executable_sha256": "$GLULXE_EXECUTABLE_SHA256"
    }
  }
}
EOF

echo "Built pinned RemGlk interpreter stack:"
echo "  RemGlk $REMGLK_TAG"
echo "  Bocfel $BOCFEL_VERSION ($BOCFEL_SHA256)"
echo "  Glulxe $GLULXE_TAG"
echo "  $BIN_ROOT/bocfel"
echo "  $BIN_ROOT/glulxe"
echo "  $BUILD_ROOT/build-manifest.json"
