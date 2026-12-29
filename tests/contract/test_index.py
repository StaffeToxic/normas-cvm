import re
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cvm_archive.cli import main
from cvm_archive.publish.index import FOLDER, build_index


ROOT = Path(__file__).parents[2]
SAMPLE = (
    "resolucoes/2026/cvm-resolucao-249-2026.md",
    "resolucoes/2026/cvm-resolucao-251-2026.md",
    "resolucoes/2026/cvm-resolucao-251-2026.consolidada.md",
    "resolucoes/2021/cvm-resolucao-37-2021.md",
    "manuais/cvm-manual-de-envio-de-informacoes-periodicas-e-eventuais.md",
)


class IndexTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in SAMPLE:
            target = self.root / FOLDER / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / FOLDER / name, target)

    def read(self, name):
        return (self.root / FOLDER / name).read_text(encoding="utf-8")

    def test_two_runs_give_the_same_files(self):
        self.assertEqual(main(["index", "--root", str(self.root)]), 0)
        self.assertEqual(build_index(self.root), build_index(self.root))
        for name, data in build_index(self.root).items():
            self.assertEqual((self.root / name).read_bytes(), data)

    def test_versions_share_a_row_and_newer_acts_come_first(self):
        main(["index", "--root", str(self.root)])
        rows = [line for line in self.read("INDICE-resolucoes.md").splitlines() if re.match(r"\| \d", line)]
        self.assertEqual([row.split(" | ")[0] for row in rows], ["| 251", "| 249", "| 37"])
        self.assertIn("[original](resolucoes/2026/cvm-resolucao-251-2026.md) · [consolidado]", rows[0])
        self.assertIn("| [Manuais e Guias](INDICE-manuais.md) | 1 | — |", self.read("INDICE.md"))
        self.assertIn("| **Total** | **4** | |", self.read("INDICE.md"))

    def test_an_unproved_revocation_is_not_presented_as_in_force(self):
        main(["index", "--root", str(self.root)])
        self.assertIn("| não comprovada |", self.read("INDICE-resolucoes.md"))
        self.assertNotIn("em vigor |", self.read("INDICE-resolucoes.md"))

    def test_the_whole_archive_is_listed_with_valid_links_and_whole_rows(self):
        files = build_index(ROOT)
        linked = set()
        for name, data in files.items():
            for line in data.decode("utf-8").splitlines():
                linked.update(re.findall(r"\]\(([a-z-]+/[^)]+\.md)\)", line))
                if name.count("INDICE-") and line.startswith("| "):
                    self.assertEqual(len(re.findall(r"(?<!\\)\|", line)), 7, line)
        archive = {path.relative_to(ROOT / FOLDER).as_posix() for path in (ROOT / FOLDER).glob("*/**/*.md")}
        self.assertEqual(linked, archive)
