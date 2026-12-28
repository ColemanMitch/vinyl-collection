"""Add an album to records.json from a GitHub issue form.

Runs in the "Add record" workflow. To try a lookup without changing anything:
    python3 scripts/add_record.py --dry-run "Artist" "Album"
"""
import json
import os
import random
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from zoneinfo import ZoneInfo

RECORDS = Path(__file__).resolve().parent.parent / "records.json"
SITE = "https://colemanmitch.github.io/vinyl-collection/"
BOT = "github-actions[bot]"

# Apple's genre names -> the genres used on the site.
GENRES = {
    "Alternative": "Indie", "Indie Rock": "Indie", "Indie Pop": "Indie",
    "Hip-Hop/Rap": "Hip-Hop", "R&B/Soul": "R&B", "Singer/Songwriter": "Folk",
    "Punk": "Rock", "Metal": "Rock", "Hard Rock": "Rock", "Dance": "Electronic",
}
# These describe the album, not the artist, so they win over the artist's usual genre.
ALBUM_GENRES = {"Holiday", "Soundtrack", "Comedy"}

EDITION = re.compile(
    r"\s*[(\[][^)\]]*\b(?:deluxe|remaster(?:ed)?|edition|expanded|anniversary|bonus|\d{4} mix)\b[^)\]]*[)\]]"
    r"|\s+-\s+EP$", re.I)
SMALL_WORDS = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to"}


# --- Matching ---------------------------------------------------------------

def norm(text):
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"['’.]", "", text.replace("&", " and "))
    return re.sub(r"[\W_]+", " ", text).strip()


def base(title):
    """Title without edition text: 'Torches (Deluxe Edition)' -> 'Torches'."""
    return EDITION.sub("", title).strip() or title


def similar(a, b):
    a, b = norm(a), norm(b)
    # "Vol. 1" and "Vol. 2" look alike but are different albums.
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def artist_key(name):
    return re.sub(r"^the ", "", norm(name))


def rank(artist, title, albums):
    """Return (match, choices). match is None when a person must choose."""
    scored = []
    for album in albums:
        a = 1.0 if artist_key(artist) == artist_key(album["artistName"]) else similar(artist, album["artistName"])
        t = similar(base(title), base(album["collectionName"]))
        exact = norm(title) == norm(album["collectionName"])
        scored.append((t, a, exact, album))
    scored.sort(key=lambda s: (-(s[0] + s[1]), not s[2], len(s[3]["collectionName"]), s[3]["releaseDate"]))

    choices, seen = [], set()
    for t, a, _, album in scored:
        key = (artist_key(album["artistName"]), norm(base(album["collectionName"])))
        if key not in seen and (t >= 0.4 or a >= 0.85):
            seen.add(key)
            choices.append(album)

    good = [s for s in scored if s[0] >= 0.88 and s[1] >= 0.85]
    if not good:
        return None, choices[:5]
    top = good[0]
    rivals = [s for s in good if norm(base(s[3]["collectionName"])) != norm(base(top[3]["collectionName"]))]
    if top[0] < 1 and rivals and top[0] - rivals[0][0] < 0.05:
        return None, choices[:5]
    return top[3], choices[:5]


# --- Apple Music ------------------------------------------------------------

def itunes(path, **params):
    url = f"https://itunes.apple.com/{path}?{urllib.parse.urlencode({**params, 'country': 'US'})}"
    request = urllib.request.Request(url, headers={"User-Agent": "vinyl-catalog/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)["results"]
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))


def find_albums(artist, title):
    # Album search alone misses some albums, so also read the artist's full list.
    found = itunes("search", term=f"{artist} {title}", entity="album", limit=25)
    for match in itunes("search", term=artist, entity="musicArtist", limit=2):
        found += itunes("lookup", id=match["artistId"], entity="album", limit=200)
    albums = {a["collectionId"]: a for a in found
              if a.get("collectionType") == "Album" and not a["collectionName"].endswith(" - Single")}
    return list(albums.values())


# --- Records ----------------------------------------------------------------

def tidy_title(name):
    if not (name.isupper() and " " in name):
        return name
    words = name.lower().split()
    return " ".join(w if i and w in SMALL_WORDS else w[:1].upper() + w[1:] for i, w in enumerate(words))


def make_record(form, album, albums, records):
    """Build the record. album is None when the user adds it without a match."""
    artist = album["artistName"] if album else form["artist"]
    title = album["collectionName"] if album else form["album"]
    notes = form["notes"]
    if title.endswith(" - EP"):
        notes = notes or "EP."
    if not EDITION.search(form["album"]):
        title = base(title)

    same_artist = [r for r in records if artist_key(r["artist"]) == artist_key(artist)]
    if same_artist:
        artist = same_artist[0]["artist"]

    apple = album.get("primaryGenreName", "") if album else ""
    genre = form["genre"]
    if not genre and apple not in ALBUM_GENRES and same_artist:
        usual = Counter(r["genre"] for r in same_artist if r.get("genre") not in ALBUM_GENRES | {None})
        genre = usual.most_common(1)[0][0] if usual else ""
    genre = genre or GENRES.get(apple, apple)

    year = form["year"]
    if not year and album:
        year = min(int(a["releaseDate"][:4]) for a in albums
                   if a["artistName"] == album["artistName"]
                   and norm(base(a["collectionName"])) == norm(base(album["collectionName"])))

    cover = album["artworkUrl100"].replace("100x100bb", "600x600bb") if album else ""
    record = {"artist": artist, "title": tidy_title(title), "year": year, "genre": genre,
              "notes": notes, "cover": cover}
    return {k: v for k, v in record.items() if v}


def upsert(records, record):
    """Add the record, or update the one from the same issue. Return 'added', 'updated' or 'duplicate'."""
    for i, old in enumerate(records):
        if old.get("issue") == record["issue"]:
            records[i] = {**old, **record}
            return "updated"
    for old in records:
        if (artist_key(old["artist"]) == artist_key(record["artist"])
                and norm(base(old["title"])) == norm(base(record["title"]))):
            return "duplicate"
    records.append(record)
    return "added"


# --- Issue form -------------------------------------------------------------

def parse_form(body):
    fields = {}
    for name, value in re.findall(r"^### (.+?)\s*\n(.*?)(?=^### |\Z)", body.replace("\r\n", "\n"), re.M | re.S):
        value = " ".join(value.split())
        fields.setdefault(name.lower(), "" if value == "_No response_" else value)
    form = {k: fields.get(k, "") for k in ("artist", "album", "genre", "year", "notes")}
    if not form["artist"] or not form["album"]:
        raise ValueError("Artist and Album are both necessary.")
    if norm(form["album"]) == "self titled":
        form["album"] = form["artist"]
    if form["genre"] == "Pick for me":
        form["genre"] = ""
    if form["year"]:
        if not re.fullmatch(r"(19|20)\d\d", form["year"]):
            raise ValueError("Year must have 4 digits, for example 1977.")
        form["year"] = int(form["year"])
    return form


def question(choices):
    ids = ",".join(str(a["collectionId"]) for a in choices)
    lines = [f"{i}. **{a['collectionName']}** by {a['artistName']} ({a['releaseDate'][:4]})"
             for i, a in enumerate(choices, 1)]
    if not lines:
        return ("I did not find this album on Apple Music.\n\n"
                "Edit the entry to correct the spelling, or reply `skip` to add it without a cover."
                "\n\n<!-- choices: -->")
    return ("I did not find a clear match. Which album is it?\n\n" + "\n".join(lines) +
            "\n\nReply with only the number. If it is not in the list, edit the entry to correct the "
            f"spelling, or reply `skip` to add it without a cover.\n\n<!-- choices:{ids} -->")


# --- GitHub -----------------------------------------------------------------

def run(*command, check=True):
    return subprocess.run(command, check=check, text=True, capture_output=True)


class Issue:
    def __init__(self, event):
        self.repo = event["repository"]["full_name"]
        self.data = event["issue"]
        self.number = str(self.data["number"])

    def _gh(self, *args):
        return run("gh", "issue", *args, "--repo", self.repo)

    def comment(self, text):
        self._gh("comment", self.number, "--body", text)

    def finish(self, title, text, reason="completed"):
        self.comment(text)
        self._gh("edit", self.number, "--title", title)
        self._gh("close", self.number, "--reason", reason)

    def last_choices(self):
        """Album ids from the newest question that this workflow asked."""
        pages = run("gh", "api", "--paginate", "--jq", ".[] | {login: .user.login, body: .body}",
                    f"repos/{self.repo}/issues/{self.number}/comments").stdout
        for comment in reversed([json.loads(line) for line in pages.splitlines()]):
            found = re.search(r"<!-- choices:([\d,]*) *-->", comment["body"])
            if comment["login"] == BOT and found:
                return [i for i in found[1].split(",") if i]
        return None


def publish(record, user):
    """Commit and push. If another entry was pushed first, start again from the new main."""
    author = ("-c", f"user.name={user['login']}",
              "-c", f"user.email={user['id']}+{user['login']}@users.noreply.github.com")
    for _ in range(5):
        records = json.loads(RECORDS.read_text())
        result = upsert(records, record)
        if result == "duplicate":
            return result
        RECORDS.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n")
        if not run("git", "status", "--porcelain", "records.json").stdout:
            return result
        verb = "Add" if result == "added" else "Update"
        run("git", *author, "commit", "-m", f"{verb} {record['title']}", "records.json")
        if run("git", "push", "origin", "HEAD:main", check=False).returncode == 0:
            return result
        run("git", "fetch", "origin", "main")
        run("git", "reset", "--hard", "origin/main")
        time.sleep(random.uniform(1, 4))
    raise RuntimeError("could not push to main after 5 tries")


def handle(event, issue):
    form = parse_form(issue.data["body"])
    album, albums = None, []

    if "comment" in event:
        reply = event["comment"]["body"].strip().lower().rstrip(".")
        if not re.fullmatch(r"\d|skip", reply):
            return
        ids = issue.last_choices()
        if ids is None:
            return
        if reply != "skip":
            if not 1 <= int(reply) <= len(ids):
                issue.comment(f"Reply with a number from 1 to {len(ids)}, or `skip`." if ids else "Reply `skip`, or edit the entry.")
                return
            albums = [a for a in itunes("lookup", id=ids[int(reply) - 1]) if a.get("collectionType") == "Album"]
            album = albums[0]
    else:
        albums = find_albums(form["artist"], form["album"])
        album, choices = rank(form["artist"], form["album"], albums)
        if not album:
            issue.comment(question(choices))
            return

    record = make_record(form, album, albums, json.loads(RECORDS.read_text()))
    created = datetime.fromisoformat(issue.data["created_at"].replace("Z", "+00:00"))
    record["added"] = created.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    record["issue"] = issue.data["number"]

    result = publish(record, issue.data["user"])
    name = f"{record['artist']} - {record['title']}"
    if result == "duplicate":
        issue.finish(name, f"**{record['title']}** by {record['artist']} is already on the shelf. I changed nothing.",
                     "not planned")
        return
    # A push made with the workflow token may not start a Pages build, so ask for one.
    build = run("gh", "api", "-X", "POST", f"repos/{issue.repo}/pages/builds", check=False)
    if build.returncode:
        print(f"Pages build request failed: {build.stderr}", file=sys.stderr)
    details = ", ".join(str(record[k]) for k in ("year", "genre") if k in record)
    cover = f"<img src=\"{record['cover']}\" width=\"200\" alt=\"Album cover\">\n\n" if "cover" in record else ""
    issue.finish(name, f"{result.capitalize()}: **{record['title']}** by {record['artist']} ({details}).\n\n{cover}"
                 f"The [site]({SITE}) updates in about 1 minute. If a detail is wrong, edit this entry "
                 "and I will update the record.")


def main():
    if sys.argv[1:2] == ["--dry-run"]:
        form = {"artist": sys.argv[2], "album": sys.argv[3], "genre": "", "year": "", "notes": ""}
        albums = find_albums(form["artist"], form["album"])
        album, choices = rank(form["artist"], form["album"], albums)
        print(json.dumps(make_record(form, album, albums, json.loads(RECORDS.read_text())), ensure_ascii=False)
              if album else question(choices))
        return
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    issue = Issue(event)
    try:
        handle(event, issue)
    except ValueError as error:
        issue.comment(f"{error} Edit the entry to correct it.")
    except Exception as error:
        if isinstance(error, subprocess.CalledProcessError):
            print(error.stderr, file=sys.stderr)
        issue.comment("Something failed while I processed this entry. Look in the Actions tab for the cause. "
                      "To try again, close and reopen this entry.")
        raise


if __name__ == "__main__":
    main()
