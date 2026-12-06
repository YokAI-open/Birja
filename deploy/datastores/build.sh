#!/usr/bin/env bash
set -euo pipefail

context=$(cd -- "$(dirname -- "$0")" && pwd -P)
case "$*" in
  ''|--require-manifest|--verify) ;;
  *) exit 2 ;;
esac
mode=${1:-}

build() {
  local service=$1 tag=$2 manifest=$3 config=$4 actual
  local inspect=(docker image inspect)
  if [[ "$mode" != --verify ]]; then
    docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
      --build-arg SOURCE_DATE_EPOCH=0 --target "$service" --tag "$tag" \
      --output type=docker,oci-mediatypes=false,rewrite-timestamp=true,unpack=false "$context"
  fi

  # The containerd store reports the manifest ID, and the classic store
  # reports the config ID. Both refer to the exact same configured filesystem.
  if [[ "$mode" == --require-manifest ]]; then inspect+=(--platform linux/amd64); fi
  actual=$("${inspect[@]}" --format '{{.Id}} {{.Os}} {{.Architecture}}' "$tag")
  if [[ "$actual" != "$manifest linux amd64" ]] &&
    [[ "$mode" == --require-manifest || "$actual" != "$config linux amd64" ]]; then
    echo "Unexpected built datastore image for $service: $actual" >&2
    return 1
  fi
  if [[ "$mode" == --verify ]]; then
    printf '%s %s\n' "$service" "${actual%% *}"
  fi
}

build postgres birja-postgres:18.7-openssl-4.0.4-r0 \
  sha256:cfa2e71288d77dfaae646f2e34b8f8a3a0bf081118208d3f276e566684f2b13b \
  sha256:3a8038e184331377813a8ac33269b8dced26358c98a6b1a6eb75732036bd4159
build redis birja-redis:8.10.3-openssl-4.0.4-r0 \
  sha256:0e5c99f2ed80c2011fcfa9a8b46b423c8236af90c4466ca794f2d9add4498cdd \
  sha256:3baf87be06832e2c77f2484013f85cf6f02346953595673ad62307f5832fc40b
