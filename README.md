# Viral Game Checker

Finds games that are climbing fast on Twitch. This first part takes a snapshot of
live streams about every 30 minutes and keeps 35 days of history.

## Setup

1. Turn on two-factor authentication for your Twitch account, then register an
   application at https://dev.twitch.tv/console/apps. Use `http://localhost` as the
   redirect URL, and choose the Confidential client type.
2. In this repository, open Settings > Secrets and variables > Actions and add
   `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET`. Never put them in a file.
3. Open Actions > Collect Twitch data > Run workflow to take the first snapshot.

## What is collected

Streams with at least 5 viewers: game totals per snapshot, each streamer's daily
average per game, and which streamers with 1,000+ viewers played each game. The
history is a SQLite file attached to the `data` release, which is public.

## Tests

`python3 -m unittest discover -s tests`
