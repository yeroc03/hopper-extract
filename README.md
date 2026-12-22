# hopper-extract

A hopper processor: every archive becomes a folder of its own name, beside
where it was, and everything else passes through unchanged.

```
Movie.2024/movie.part1.rar  movie.part2.rar  movie.nfo
  ->  Movie.2024/movie/movie.mkv  Movie.2024/movie.nfo
```

A release without archives comes out exactly as it went in, so extract can
sit in front of any lane: whatever comes off the seedbox, packed or not,
reaches the next hopper as files.

```
process        the executable hopper runs: process INPUT OUTPUT (no arguments)
Dockerfile     the tool image: unar and lsar (The Unarchiver), on Debian slim
hopper.toml    what it says about itself: consumes = true, [needs] docker
test.py        its tests: python3 test.py
_simulate.sh   plays hopper when you run process by hand (hopper-processor-template's, as it is)
```

## What it does

For each release (each top-level folder or file of the job):

1. **Every archive is opened into a folder of its own name**, beside it:
   `movie.tar.gz` becomes `movie/`. The name is the archive's, with its
   archive and volume suffixes taken off, so a set is named once:
   `movie.part1.rar`, `movie.7z.001` and `split.z01`/`split.zip` become
   `movie/`, `movie/` and `split/`. If that name is taken, it's `movie (2)`.
   Nothing is ever merged into a folder that's there.
2. **A set of volumes is one archive.** `lsar` names a set's volumes
   (`.part1.rar` ..., `.rar .r00` ..., `.z01` ... `.zip`, `.7z.001` ...), and
   they're opened together, once.
3. **Archives inside archives are opened too** (a zip of RARs), round by
   round, up to `EXTRACT_ROUNDS`.
4. **Everything else passes through**: moved to the output unchanged (a
   rename, so hopper sees the same file placed).
5. **All or nothing.** If any archive in a release can't be opened
   (damaged, an incomplete set, a password), nothing of that release is
   touched: it stays in the input, so hopper sets the whole release aside
   together, with the reason. A release is never half in the library.

An archive is a file whose **name** says so (`.rar .r00 .zip .z01 .7z .001
.tar .tar.gz .tgz .gz .bz2 .xz .cab .arj .lzh`). Its contents don't decide:
an `.epub`, `.cbz` or `.docx` is a zip inside and passes through whole, and
so does an `.iso`, which is often a film.

Opened archives are consumed (hopper records them so), and their folders
are new.

## Using it

```yaml
extract:
  image: hopper:latest
  restart: unless-stopped
  init: true
  stop_grace_period: 30s
  environment:
    PUID: ${PUID}
    PGID: ${PGID}
    HOPPER_NAME: extract
    HOPPER_INPUT: /volume2/movies/_download
    HOPPER_OUTPUT: /volume2/movies/_extracted        # the next hopper's input
    HOPPER_PROCESS: ${PROCESSORS}/extract.git@v1.0    # a tag you've tried
  volumes:
    - /var/run/docker.sock:/var/run/docker.sock
    - /volume2/movies:/volume2/movies
    - /volume1/docker/hopper/media/extract/data:/data
```

Or in hop, in front of FileBot:

```
@extract = extract
#extract = (@extract)
$download > #extract | #movies > $sorted
```

## Environment

| Variable | Default | |
|---|---|---|
| `EXTRACT_IMAGE` | `hopper-extract:1` | The tool image. A name without a registry that isn't there yet is built from this repository's `Dockerfile` the first time a job needs it; a name with one (`gitea.home.lan/...`) is pulled. |
| `EXTRACT_ROUNDS` | `3` | How deep archives inside archives are opened. |

## By hand

Run it on a few samples before it goes into a hopper:

```bash
sudo ./process ~/samples ~/out
```

The samples are copied, never changed: a folder of them, or one file. What it
finishes ends up in the output folder, never over a file that's there, and you're
told what became of each:

```
== what hopper would do
  placed      Movie.2024/movie/movie.mkv (made by process)
  placed      Movie.2024/movie.nfo
  consumed    Movie.2024/movie.part1.rar: process deleted it
```

It runs in a job folder like hopper's, `.hoppertest` beside `process`, which stays
until the next run for you to look at. `sudo` is for Docker: `process` still runs as
you, and the files are yours. The first run builds the tool image. Settings go after
`sudo`: `sudo EXTRACT_ROUNDS=1 ./process ...`.

`python3 test.py` runs its tests. They need `unar` (`apt install unar`), not Docker.

Still to try on the NAS: RAR sets (old `.rar .r00` naming too), the tool image
itself, and an archive with a password (it should fail, not wait for one).

## Installing

hopper fetches it. Keep it as `extract` in your Gitea's `hopper-processor`
organization, and name it in `HOPPER_PROCESS` by its address, pinned to a
tag you've tried:

```yaml
HOPPER_PROCESS: ${PROCESSORS}/extract.git@v1.0
```

To work on it, clone it somewhere on the NAS, mount that folder at its own
path, and name the folder instead. Needs hopper 0.8.0 or later.
