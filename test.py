"""Tests for hopper-extract: python3 test.py

Each one makes some samples, runs ./process on them as you would by hand, and looks at what
landed in the output folder and what was set aside. docker is a stand-in that runs the
same unar and lsar on this machine, so the tests that open archives need them (apt install unar)."""
import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

# docker run [options] IMAGE WORDS...: a stand-in that does the tool's work on this machine. The
# container has the job folder at its own path, so a path means the same here. It notes every call,
# and refuses one that hopper couldn't clean up after (no label) or whose files wouldn't be yours.
DOCKER = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
words = sys.argv[1:]
if words[0] != "run":
    sys.exit(0)
with open(os.environ["TEST_LOG"], "a") as log:
    log.write(json.dumps(words) + "\\n")
given, rest = {}, words[1:]
while rest[0].startswith("-"):
    if rest[0] == "--rm":
        rest = rest[1:]
        continue
    given.setdefault(rest[0], []).append(rest[1])
    rest = rest[2:]
for option, value in (("--user", "HOPPER_USER"), ("--label", "HOPPER_LABEL")):
    if given.get(option) != [os.environ[value]]:
        sys.exit(f"docker stand-in: {option} isn't ${value}")
if f"{os.environ['HOPPER_JOB_DIR']}:{os.environ['HOPPER_JOB_DIR']}" not in given["-v"]:
    sys.exit("docker stand-in: the job folder isn't mounted at its own path")
os.environ.update(pair.split("=", 1) for pair in given.get("-e", []))
os.chdir(given.get("-w", ["/"])[0])
image, tool = rest[0], rest[1:]
os.execvp(tool[0], tool)
'''


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        # A copy, so a test never empties the .hoppertest you're looking at. A space, on purpose.
        self.processor = shutil.copytree(HERE, self.root / "my processor",
                                         ignore=shutil.ignore_patterns(".git", ".hoppertest", "__pycache__"))
        self.job = self.processor / ".hoppertest"
        self.samples, self.output = self.root / "samples", self.root / "output"
        self.calls = self.root / "docker.log"
        docker = self.root / "bin" / "docker"
        docker.parent.mkdir()
        docker.write_text(DOCKER)
        docker.chmod(0o755)

    def sample(self, name, content="x"):
        path = self.samples / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def run_process(self, *arguments, exits=0, **env):
        """./process SAMPLES OUTPUT [arguments]. What it printed is in .stdout and .stderr."""
        by_hand = {name: value for name, value in os.environ.items() if not name.startswith(("HOPPER_", "SUDO_"))}
        by_hand.update(PATH=f"{self.root / 'bin'}:{os.environ['PATH']}", TEST_LOG=str(self.calls), **env)
        result = subprocess.run([self.processor / "process", self.samples, self.output, *arguments],
                                env=by_hand, capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, exits, result.stdout + result.stderr)
        return result

    def placed(self):
        """What's in the output folder now: path -> content."""
        return {path.relative_to(self.output).as_posix(): path.read_text()
                for path in sorted(self.output.rglob("*")) if path.is_file()}

    def became(self, result, what):
        """The files the report says became this ("set aside", "consumed"...): path -> the rest of its line."""
        report = result.stdout.split("== what hopper would do", 1)[1].splitlines()
        lines = [line[12:].strip() for line in report if line.startswith("  ") and line[2:12].strip() == what]
        return dict((line.partition(": ")[0], line.partition(": ")[2]) for line in lines)

    def docker_calls(self):
        """Every docker run, as its words."""
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []


@unittest.skipUnless(shutil.which("unar") and shutil.which("lsar"), "needs unar and lsar: apt install unar")
class ProcessTests(Base):
    def pack(self, name, files, kind=None):
        """An archive in the samples, holding files: {path: content}."""
        path = self.samples / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith(".zip") or kind == "zip":
            with zipfile.ZipFile(path, "w") as archive:
                for file, content in files.items():
                    archive.writestr(file, content)
        else:
            with tarfile.open(path, "w:gz") as archive:
                for file, content in files.items():
                    data = content if isinstance(content, bytes) else content.encode()
                    entry = tarfile.TarInfo(file)
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
        return path

    def test_an_archive_becomes_a_folder_beside_where_it_was(self):
        self.pack("Movie.2024/movie.tar.gz", {"movie.mkv": "film", "extras/a.txt": "a"})
        self.sample("Movie.2024/movie.nfo", "nfo")
        result = self.run_process()
        self.assertEqual(self.placed(), {"Movie.2024/movie/movie.mkv": "film", "Movie.2024/movie/extras/a.txt": "a",
                                         "Movie.2024/movie.nfo": "nfo"})
        self.assertEqual(list(self.became(result, "consumed")), ["Movie.2024/movie.tar.gz"])

    def test_what_isn_t_an_archive_passes_through_as_it_is(self):
        self.sample("Show/ep1.mkv", "one")
        self.pack("book.epub", {"mimetype": "epub"}, kind="zip")        # a zip inside, by another name
        result = self.run_process()
        self.assertEqual(sorted(self.became(result, "placed")), ["Show/ep1.mkv", "book.epub"])

    def test_a_set_of_volumes_is_one_archive(self):
        whole = self.pack("split.zip", {"big.bin": "0123456789" * 50})
        data = whole.read_bytes()
        whole.unlink()
        for number in range(0, len(data), 200):
            (self.samples / f"split.zip.{number // 200 + 1:03}").write_bytes(data[number:number + 200])
        result = self.run_process()
        self.assertEqual(self.placed(), {"split/big.bin": "0123456789" * 50}, result.stdout)

    def test_a_set_without_its_first_part_is_left_whole(self):
        self.sample("Rel/split.zip.002", "part")
        self.sample("Rel/film.nfo", "nfo")
        result = self.run_process()
        self.assertEqual(self.placed(), {})
        aside = self.became(result, "set aside")
        self.assertEqual(sorted(aside), ["Rel/film.nfo", "Rel/split.zip.002"])
        self.assertIn("first part is missing", aside["Rel/film.nfo"])

    def test_archives_inside_archives_as_deep_as_you_say(self):
        inner = self.pack("inner.tar.gz", {"a.txt": "a"}).read_bytes()
        (self.samples / "inner.tar.gz").unlink()
        self.pack("outer.tar.gz", {"inner.tar.gz": inner})
        self.run_process()
        self.assertEqual(self.placed(), {"outer/inner/a.txt": "a"})
        shutil.rmtree(self.output)
        self.run_process(EXTRACT_ROUNDS="1")
        self.assertEqual([p.name for p in self.output.rglob("*") if p.is_file()], ["inner.tar.gz"])

    def test_a_damaged_archive_leaves_its_whole_release_and_no_other(self):
        self.pack("Bad/good.tar.gz", {"a.txt": "a"})
        self.sample("Bad/broken.zip", "not a zip")
        self.pack("Fine/b.tar.gz", {"b.txt": "b"})
        result = self.run_process()
        self.assertEqual(self.placed(), {"Fine/b/b.txt": "b"})
        aside = self.became(result, "set aside")
        self.assertEqual(sorted(aside), ["Bad/broken.zip", "Bad/good.tar.gz"])
        self.assertIn("broken.zip", aside["Bad/good.tar.gz"])

    def test_a_taken_name_gets_a_number(self):
        self.pack("Rel/a.tar.gz", {"x.txt": "from the archive"})
        self.sample("Rel/a/x.txt", "already there")
        self.run_process()
        self.assertEqual(self.placed(), {"Rel/a/x.txt": "already there", "Rel/a (2)/x.txt": "from the archive"})


if __name__ == "__main__":
    unittest.main()
