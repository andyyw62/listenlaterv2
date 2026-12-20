# LISTEN LATER v2

A server-backed music discovery and listening journal, rebuilt from the Listen Later v1 workflow. Each account has its own persistent library, projects, and profile. No user data or passwords are bundled with this source.

## Start locally

Install Python 3.11+ and open a terminal in this folder.

**Windows PowerShell**
```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app:APP --host 127.0.0.1 --port 8000
```

**macOS / Linux**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app:APP --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 in a browser. Create an account with a username and password, then select **Library → Import**. Choose your original `listen-later-backup (1).json`. The migration was tested against all 199 records; a second import skips existing records. Optional broad genre suggestions are editable and may be imperfect. The app does not automatically migrate old localStorage or expose the backup to other people.

## What is included

- Independent accounts and database-backed libraries, persistent sessions, and opt-in music-only profiles; search shared usernames, follow/unfollow, and save a shared favorite. No DMs or public notes.
- Album, EP, single, mixtape, feature/collaboration, compilation, remix, live and other types; chronological artist views, catalog lookup, edition lookup, missing-release indicators, artist progress and projects.
- Music organization: genre, subgenre, mood, era, priority, release date, sound profile, tags, producer, collaborators, samples/influences, and region.
- Discovery: starter genre and artist suggestions, essential album shelf, queue randomizer, priority/history-based recommendation ranking, new-sound filtering, and connections built from saved credits and tags.
- Listening: status, progress percentage, ratings, favorite tracks, private notes/reviews, dates, links, artwork, estimated duration and a personal library.
- Calendar, weekly goals, genre and artist challenges, producer/era/region/mood projects, completion badges.
- Stats: listening time (when durations are entered), completed releases, ratings, genre diversity, listening streaks, discovery sources, artist progress, and favorites.
- JSON export of your releases.

## Full catalog coverage

Catalog searches use the public MusicBrainz API. Search an artist, choose the matching identity, and inspect three views: release groups, individual editions, and credited collaborative recordings. Use “Load next page” until no more pages are returned and “Add all displayed” to save the selected collection. Guest appearances are based on multi-artist recording credits rather than every possible feature; not all catalog entries or versions are in MusicBrainz. Artist completion is explicitly based on saved releases, not an unverifiable claim about the entire artist's catalog. Missing releases, unofficial material, and alternate releases can be added manually. Imported older entries retain their Spotify links. The app does not stream music or automatically read playback history from Spotify. The catalog requires outbound internet access to musicbrainz.org. The live metadata service was not reachable/tested in the build environment.

Discovery suggestions are curated starters and local heuristics based on saved tags, credit data, priorities and ratings, not a streaming-provider recommendation service; they cannot infer credits that have not been supplied.

## Make it available to multiple people

All users must use the **same running server and persistent database**. GitHub Pages can host the old static site but does not run this server. You can deploy the supplied Dockerfile on a host that supports containers and persistent disk, or install Python on a server you control. Configure the host's persistent volume at /data when using the Dockerfile; set the following variables:

- `LISTEN_LATER_DB=/data/listenlater.sqlite3` (persistent writable location)
- `LISTEN_LATER_SECURE_COOKIE=1` (when serving through HTTPS)

Use HTTPS, configure your host to route its public URL to port 8000, keep a database backup, and limit who can register while the project is in testing. Do not expose the database file. There are no default accounts; each person creates their own account. Private is the default. A shared profile reveals only the username, completed release count, distinct completed artists, and the top twelve completed releases rated 8+; it does not expose queue contents, notes, exact dates, or login details. The app does not ask for a real name, email, location or photo.

This is a working development prototype, not a production security audit. Before inviting a broader public audience, add a managed account-recovery workflow, production-grade traffic limits, abuse reporting/moderation, backup monitoring, and account/data deletion controls; review privacy and hosting configuration. HTTPS and persistent database hosting are necessary. Accounts and profiles are not yet hosted online.

## Validation

Python and JavaScript syntax checked. Verified registration, login, logout, 199-entry import, duplicate handling, cross-account library/project separation, shared-profile visibility, and following in a temporary test database. The full browser UI and live catalog lookup were not exercised because the build environment lacks a working browser binary and external catalog access.
