import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = (
    'return{ ["settings"] = { ["nixd"] = { ["formatting"] = { '
    '["command"] = { "nixfmt" } }, ["nixpkgs"] = { ["expr"] = '
    '"import <nixpkgs> { }" }, ["options"] = { ["darwin"] = { '
    '["expr"] = "(builtins.getFlake (toString ./.)).darwinConfigurations.example.options" }, '
    '["home_manager"] = { ["expr"] = "(builtins.getFlake (toString ./.)).homeConfigurations.example.options" }, '
    '["nixos"] = { ["expr"] = "(builtins.getFlake (toString ./.)).nixosConfigurations.example.options" } } } } }\n'
)


class NixdActivationTest(unittest.TestCase):
    def test_dry_run_preserves_existing_file_and_normal_run_writes_config(self):
        # The activation dry-run must not truncate the generated configuration.
        expression = '''let m = import ./home/nixd.nix {
          lib.hm.dag.entryAfter = _: value: value;
          dotfiles = { hostname = "example"; username = "example"; profile = "home"; };
        }; in m.home.activation.writeNixdConfig'''
        fragment = json.loads(subprocess.check_output(
            ["nix-instantiate", "--eval", "--strict", "--json", "--expr", expression],
            cwd=ROOT, text=True,
        ))
        with tempfile.TemporaryDirectory() as home:
            target = Path(home) / ".config/nvim/after/lsp/nixd.lua"
            target.parent.mkdir(parents=True)
            target.write_text("existing")
            env = {**os.environ, "HOME": home}
            subprocess.run(["bash", "-e", "-c", "run() { :; }\n" + fragment],
                            env=env, check=True)
            self.assertEqual(target.read_text(), "existing")
            subprocess.run(["bash", "-e", "-c", 'run() { "$@"; }\n' + fragment],
                            env=env, check=True)
            self.assertEqual(target.read_text(), EXPECTED)


if __name__ == "__main__":
    unittest.main()
