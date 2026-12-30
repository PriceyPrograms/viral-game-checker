# Viral Game Checker

Finds games that are climbing fast on Twitch. This first part takes a snapshot of
live streams several times a day (GitHub decides how often) and keeps 35 days of history.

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

## Scoring

`score.py` checks each game against four tests: at least 2,000 viewers now, 50% growth
in its share of Twitch viewers over the week before, three streamers with 1,000+
viewers, and small streamers getting 25% more than their own usual. The cutoffs are at
the top of the file. Results are on the dashboard and in each run's
summary. "Not yet" means there is too little history to judge.

## Dashboard and alerts

The dashboard is published with GitHub Pages (Settings > Pages > Source: GitHub Actions).
For alerts, save a Discord webhook address as the `DISCORD_WEBHOOK_URL` secret. A game is
announced when it passes all four tests, at most once a week.

## Tests

`python3 -m unittest discover -s tests`
