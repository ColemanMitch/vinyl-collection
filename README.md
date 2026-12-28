# The Record Shelf

A catalog of our vinyl collection. Static site, hosted on GitHub Pages. No build step.

## Add a record from your phone

1. Open the [Add a record form](https://github.com/ColemanMitch/vinyl-collection/issues/new?template=add-record.yml) in your browser. Add it to your home screen for next time.
2. Type the artist and album, then submit.
3. The "Add record" Action finds the cover, year and genre on Apple Music, updates `records.json`, and replies on the entry.

If there is no clear match, the Action asks you to choose. To correct a record, edit its entry. For a reissue, Apple Music can give the reissue year, so type the original year in the form.

Only approved accounts can add records. The list is in `.github/workflows/add-record.yml`.

## Add a record by hand

1. Open `records.json` on github.com and click the pencil icon (Edit).
2. Copy one entry, paste it after a comma, and change the values.
3. Click **Commit changes**. The live site updates in about 1 minute.

Template (only `artist` and `title` are required):

```json
{
  "artist": "Artist Name",
  "title": "Album Title",
  "year": 1975,
  "genre": "Rock",
  "label": "Record Label",
  "format": "LP",
  "vinyl": "Black",
  "condition": "VG+",
  "notes": "Where we got it, favorite track, etc.",
  "added": "2026-12-20",
  "cover": "covers/album-title.jpg",
  "discogs": "https://www.discogs.com/release/..."
}
```

| Field | What it does |
| --- | --- |
| `genre` | Makes a filter button at the top of the page. Keep spelling the same across records. |
| `added` | Date as `YYYY-MM-DD`. Used by the "Recently added" sort. |
| `cover` | Optional. A full image URL (current covers come from Apple Music), or a path to an image you upload to the `covers/` folder. Without it, or if the image fails to load, the site draws a sleeve for you. |
| `discogs` | Optional. Link shown in the record's detail view. |

Condition grades: `M` (mint), `NM` (near mint), `VG+`, `VG`, `G+`, `G`, `F`, `P`.

## Common mistakes

- A missing or extra comma between entries breaks the whole file. If the site shows "Could not load records.json", check commas first.
- Use straight quotes (`"`), not curly quotes.

## Run locally

```bash
python3 -m http.server 8000
```

Then open http://localhost:8000.
