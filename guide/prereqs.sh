#!/usr/bin/env bash
# Prerequisites for the Safety Events Data Lake learning project.
# Checks every tool the build guide needs and installs the missing user-level ones.
# Safe to run again any time: it only installs what is missing. Never needs sudo.
#
# Run from the project root:   bash guide/prereqs.sh
# Expects the LocalStack folder next to the project (../emulator); override with EMULATOR_DIR=/path.

set -u
PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EMULATOR="${EMULATOR_DIR:-$(cd "$PROJECT/.." && pwd)/emulator}"
export PATH="$HOME/.local/bin:$PATH"

ok=0; fail=0
pass() { printf '  \033[32mOK\033[0m    %-22s %s\n' "$1" "$2"; ok=$((ok + 1)); }
miss() { printf '  \033[31mFIX\033[0m   %-22s %s\n' "$1" "$2"; fail=$((fail + 1)); }
info() { printf '  ....  %s\n' "$1"; }

echo "== Tools"

# Docker (needed for LocalStack); installing it needs sudo, so only check.
if docker info >/dev/null 2>&1; then pass docker "$(docker --version | cut -d, -f1)"
else miss docker "not running or no permission: start Docker / add yourself to the docker group"; fi

# Terraform; installing it needs sudo (apt), so only check.
if command -v terraform >/dev/null; then pass terraform "$(terraform version | head -1)"
else miss terraform "not found: install from https://developer.hashicorp.com/terraform/install"; fi

# uv (installs the Python tools below).
if command -v uv >/dev/null; then pass uv "$(uv --version)"
else miss uv "not found: curl -LsSf https://astral.sh/uv/install.sh | sh"; fi

# tflocal: Terraform pointed at LocalStack.
if ! command -v tflocal >/dev/null && command -v uv >/dev/null; then
  info "installing tflocal (uv tool install terraform-local)"
  uv tool install terraform-local >/dev/null 2>&1
fi
if command -v tflocal >/dev/null; then pass tflocal "$(tflocal version 2>/dev/null | head -1)"
else miss tflocal "install failed: run 'uv tool install terraform-local' and read the error"; fi

# AWS CLI + awsl helper (aws CLI pointed at LocalStack).
if ! command -v aws >/dev/null && command -v uv >/dev/null; then
  info "installing AWS CLI (uv tool install awscli)"
  uv tool install awscli >/dev/null 2>&1
fi
if command -v aws >/dev/null; then pass aws "$(aws --version 2>&1 | cut -d' ' -f1)"
else miss aws "install failed: run 'uv tool install awscli'"; fi
if command -v awsl >/dev/null; then pass awsl "LocalStack helper"
else miss awsl "missing ~/.local/bin/awsl: ask Claude to recreate it"; fi

# Python 3.10+
if python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then pass python3 "$(python3 --version)"
else miss python3 "need Python 3.10 or newer"; fi

# git
if command -v git >/dev/null; then pass git "$(git --version)"
else miss git "not found"; fi

echo
echo "== LocalStack"
if [ -f "$EMULATOR/.env" ] && grep -q '^LOCALSTACK_AUTH_TOKEN=..*' "$EMULATOR/.env"; then pass "auth token" "set in emulator/.env"
else miss "auth token" "add LOCALSTACK_AUTH_TOKEN to $EMULATOR/.env"; fi

if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -qx aws-emulator; then
  info "starting LocalStack (docker compose up -d)"
  (cd "$EMULATOR" && docker compose up -d >/dev/null 2>&1)
  for _ in $(seq 1 30); do curl -sf localhost:4566/_localstack/health >/dev/null && break; sleep 2; done
fi
if curl -sf localhost:4566/_localstack/info 2>/dev/null | grep -q '"is_license_activated": *true'; then
  pass localstack "running on :4566, license active"
elif curl -sf localhost:4566/_localstack/health >/dev/null 2>&1; then
  miss localstack "running but license NOT active: check the token"
else
  miss localstack "not reachable: docker logs aws-emulator"
fi
if command -v awsl >/dev/null && awsl sts get-caller-identity >/dev/null 2>&1; then pass "awsl -> localstack" "answers"
else miss "awsl -> localstack" "no answer from LocalStack"; fi

echo
echo "== Project"
if [ -d "$PROJECT/.venv" ]; then pass venv "$PROJECT/.venv"
else
  info "creating venv with boto3 + pytest"
  (cd "$PROJECT" && uv venv -q .venv && VIRTUAL_ENV="$PROJECT/.venv" uv pip install -q boto3 pytest) \
    && pass venv "created: source .venv/bin/activate" || miss venv "could not create .venv"
fi

echo
if [ "$fail" -eq 0 ]; then
  echo "All $ok checks passed. Next: Step 0 in guide/BUILD-GUIDE.md (folders, .gitignore, git init, first commit)."
else
  echo "$ok passed, $fail to fix (lines marked FIX above). Fix them, then run this script again."
  exit 1
fi
