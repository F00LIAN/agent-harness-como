"""Unit tests for the como CLI entrypoint."""

from __future__ import annotations

import unittest

from click.testing import CliRunner

from como import __version__
from como.cli import cli


class TestCliVersion(unittest.TestCase):
    """Test suite for CLI version option."""

    def test_version_flag(self) -> None:
        """`como --version` prints the package version and exits cleanly."""
        runner = CliRunner()
        result = runner.invoke(cli, ["--version"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn(f"como, version {__version__}", result.output)


if __name__ == "__main__":
    unittest.main()
