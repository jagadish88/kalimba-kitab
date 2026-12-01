#!/usr/bin/env python3
"""Add a sung rendition of a song to the sources, without downloading it.

    python scripts/vocal_melody/add_vocal_source.py rs000111 https://www.youtube.com/watch?v=...

- sources/sources.csv: a new row (next free src id, title from YouTube, empty local_path =
  not downloaded) - unless the video is already listed under any url form (watch, shorts,
  youtu.be), in which case its source id is reused and nothing is added.
- data/raw_data/video/video_catalog.csv: `song, src, , vocal_melody`, unless the song
  already has a row for that source.
No source_provenance.csv row: that lists local files, and nothing is downloaded yet
(make_tutorial.py downloads it and adds the provenance when the song's video is made).
Run from the repository root.
"""
import csv, datetime, re, subprocess, sys

SOURCES = "sources/sources.csv"
VCAT = "data/raw_data/video/video_catalog.csv"


def video_id(url):
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([\w-]{11})", url)
    if not m:
        sys.exit(f"not a YouTube video link: {url}")
    return m.group(1)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    song, url = sys.argv[1], sys.argv[2]
    titles = {r["song_id"]: r["title"] for r in csv.DictReader(open("data/raw_data/text/catalog.csv", encoding="utf-8"))}
    if song not in titles:
        sys.exit(f"{song} is not in data/raw_data/text/catalog.csv")
    vid = video_id(url)
    rows = list(csv.DictReader(open(SOURCES, encoding="utf-8")))
    hit = next((r for r in rows if r["url"] and vid in r["url"]), None)
    if hit:
        src = hit["source_id"]
        print(f"already in sources: {src} {hit['title']}")
    else:
        src = "src%06d" % (max(int(r["source_id"][3:]) for r in rows) + 1)
        title = subprocess.run(["yt-dlp", "--no-update", "--print", "%(title)s", url],
                               capture_output=True, text=True, check=True).stdout.strip()
        with open(SOURCES, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([src, title, url, "", datetime.date.today().isoformat()])
        print(f"sources.csv: {src} {title}")
    cat = list(csv.reader(open(VCAT, encoding="utf-8")))
    have = [r for r in cat if r[:2] == [song, src]]
    if have:
        print(f"video_catalog: {song} already has {src} ({have[0][3]})")
    else:
        with open(VCAT, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([song, src, "", "vocal_melody"])
        print(f"video_catalog: {song} {titles[song]} <- {src} vocal_melody (not downloaded)")
    n = sum(1 for r in cat if r[0] == song and r[3] == "vocal_melody") + (0 if have else 1)
    print(f"{song} now has {n} vocal_melody source(s)")


if __name__ == "__main__":
    main()
