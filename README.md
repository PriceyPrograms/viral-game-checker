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

## Timer

GitHub's own schedule runs only a few times a day, so a cron-job.org job starts the
"Collect Twitch data" workflow every 30 minutes through GitHub's workflow dispatch API.
GitHub's schedule stays on as a backup. If collection slows down, check that:

- the job's GitHub token (Actions: read and write, this repository only) has not expired
- cron-job.org has not turned the job off, which it does after repeated failures
- GitHub still supports API version 2022-11-28, which the job uses because it sends no
  version header. GitHub plans to retire it on 10 March 2028. Before then, add an
  `X-GitHub-Api-Version` header with a newer version.

## Scoring

`score.py` checks each game against four tests: at least 2,000 viewers now, 50% growth
in its share of Twitch viewers over the week before, three streamers with 1,000+
viewers, and small streamers getting 25% more than their own usual. The cutoffs are at
the top of the file. Results are on the dashboard and in each run's
summary. "Not yet" means there is too little history to judge.

## YouTube

With a YouTube Data API key saved as the `YOUTUBE_API_KEY` secret, `youtube.py` checks the
top 20 games every 6 hours, which stays under YouTube's limit of 100 searches a day. The
numbers are shown on the dashboard and do not affect the tests.

## Dashboard and alerts

The dashboard is published with GitHub Pages (Settings > Pages > Source: GitHub Actions).
For alerts, save a Discord webhook address as the `DISCORD_WEBHOOK_URL` secret. A game is
announced when it passes all four tests, at most once a week.

## Tests

`python3 -m unittest discover -s tests`
