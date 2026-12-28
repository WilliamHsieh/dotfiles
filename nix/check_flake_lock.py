#!/usr/bin/env python3
"""Reject silent major-version jumps in flake.lock semver input refs."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SEMVER_REF = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
HOMEBREW_PIN = re.compile(
  r"""url\s*=\s*"github:Homebrew/brew/(\d+\.\d+\.\d+)\"""",
  re.IGNORECASE,
)
LOCK_GIT_PATH = "flake.lock"


def load_lock(text: str) -> dict:
  return json.loads(text)


def semver_refs(lock: dict) -> dict[str, str]:
  refs = {}
  for name, node in lock.get("nodes", {}).items():
    ref = (node.get("original") or {}).get("ref")
    if isinstance(ref, str) and SEMVER_REF.match(ref):
      refs[name] = ref
  return refs


def major(ref: str) -> int:
  match = SEMVER_REF.match(ref)
  if match is None:
    raise ValueError(f"not a semver ref: {ref}")
  return int(match.group(1))


def git_show(rev: str, path: str) -> str | None:
  result = subprocess.run(
    ["git", "show", f"{rev}:{path}"],
    check=False,
    capture_output=True,
    text=True,
  )
  if result.returncode != 0:
    return None
  return result.stdout


def resolve_base(explicit: str | None) -> str | None:
  if explicit:
    return explicit

  env_base = os.environ.get("FLAKE_LOCK_BASE")
  if env_base:
    return env_base

  for candidate in ("origin/master", "master", "HEAD"):
    probe = subprocess.run(
      ["git", "rev-parse", "--verify", candidate],
      check=False,
      capture_output=True,
      text=True,
    )
    if probe.returncode == 0:
      return candidate
  return None


def pinned_homebrew_ref(flake_nix: str) -> str | None:
  match = HOMEBREW_PIN.search(flake_nix)
  return match.group(1) if match else None


def major_jumps(
  base_refs: dict[str, str], current_refs: dict[str, str]
) -> list[tuple[str, str, str]]:
  jumps = []
  for name, current in current_refs.items():
    previous = base_refs.get(name)
    if previous is None:
      continue
    if major(previous) != major(current):
      jumps.append((name, previous, current))
  return jumps


def format_jump(name: str, previous: str, current: str) -> str:
  restore = (
    f"Restore {name} to a {major(previous)}.x ref in flake.lock"
  )
  if name == "brew-src":
    return (
      f"{name} major version jumped from {previous} to {current}. "
      f"{restore}, or pin the accepted version in flake.nix as "
      f'url = "github:Homebrew/brew/{current}"; '
      f'and set homebrew.inputs.brew-src.follows = "brew-src".'
    )
  return (
    f"{name} major version jumped from {previous} to {current}. "
    f"{restore}, or pin the accepted {current} ref in flake.nix."
  )


def check(lock_path: Path, flake_path: Path, base: str | None) -> list[str]:
  errors: list[str] = []
  current_lock = load_lock(lock_path.read_text())
  current_refs = semver_refs(current_lock)
  flake_nix = flake_path.read_text() if flake_path.exists() else ""
  pinned = pinned_homebrew_ref(flake_nix)

  brew_ref = current_refs.get("brew-src")
  if pinned and brew_ref and major(pinned) != major(brew_ref):
    errors.append(
      f"flake.lock brew-src is {brew_ref}, but flake.nix pins Homebrew "
      f"{pinned}. Update the pin or restore brew-src to {major(pinned)}.x."
    )

  if base is None:
    return errors

  base_text = git_show(base, LOCK_GIT_PATH)
  if base_text is None:
    return errors

  base_refs = semver_refs(load_lock(base_text))
  for name, previous, current in major_jumps(base_refs, current_refs):
    if name == "brew-src" and pinned and major(pinned) == major(current):
      continue
    errors.append(format_jump(name, previous, current))
  return errors


def self_test() -> None:
  assert major("6.0.22") == 6
  assert major_jumps({"brew-src": "5.1.14"}, {"brew-src": "6.0.1"}) == [
    ("brew-src", "5.1.14", "6.0.1")
  ]
  assert major_jumps({"brew-src": "6.0.22"}, {"brew-src": "7.0.15"}) == [
    ("brew-src", "6.0.22", "7.0.15")
  ]
  assert major_jumps({"brew-src": "6.0.15"}, {"brew-src": "6.0.22"}) == []
  assert pinned_homebrew_ref('url = "github:Homebrew/brew/7.0.15";') == "7.0.15"
  message = format_jump("brew-src", "6.0.22", "7.0.15")
  assert "6.0.22" in message and "7.0.15" in message
  assert "flake.nix" in message


def main() -> int:
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--lock", default="flake.lock")
  parser.add_argument("--flake", default="flake.nix")
  parser.add_argument("--base", default=None)
  parser.add_argument("--self-test", action="store_true")
  args = parser.parse_args()

  if args.self_test:
    self_test()
    print("self-test passed")
    return 0

  errors = check(Path(args.lock), Path(args.flake), resolve_base(args.base))
  if errors:
    print("flake.lock major-version check failed:", file=sys.stderr)
    for error in errors:
      print(f"  {error}", file=sys.stderr)
    return 1
  return 0


if __name__ == "__main__":
  sys.exit(main())
