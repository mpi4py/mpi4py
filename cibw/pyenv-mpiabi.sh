#!/bin/bash
set -euo pipefail

MPI_ABI=${1:-${MPI4PY_LOCAL_VERSION:-mpich}}
[[ "$MPI_ABI" == mpiabi ]] || exit 0

if command -v uv >/dev/null 2>&1; then
    pip() { uv pip "$@"; }
else
    pip() { python -m pip "$@"; }
fi

case "$(uname)" in
    Linux|Darwin) mpi=mpich   ;;
    *NT*)         mpi=impi-rt ;;
esac

{ set -x; } 2>/dev/null
pip install "$mpi"
{ set +x; } 2>/dev/null
