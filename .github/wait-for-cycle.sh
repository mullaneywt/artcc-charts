#!/usr/bin/env bash
# Waits for the next FAA cycle if it is less than 16 hours away, then starts publish.yml.
# new-cycle.yml runs this, and says why. A job may last 6 hours at most, so after 5 hours this starts
# new-cycle.yml again, which waits on. "gh" is GitHub's command line tool, which every GitHub runner has.
# tests/test_wait.py tries it with stand-ins for gh, sleep and the time.
set -euo pipefail

FROM=$((16 * 3600))    # seconds before a new cycle from which it is worth waiting
LONGEST=$((5 * 3600))  # seconds that one job waits
AFTER=60               # seconds after the start of the cycle, in case the clocks differ a little

# The dates come from cycle.py, which the build uses too, so the two always agree.
left=$(python3 -c "
from datetime import datetime, timezone
from artcc_charts.cycle import Cycle
print(int((Cycle.current().end - datetime.now(timezone.utc)).total_seconds()))")

if [ "$left" -gt "$FROM" ]; then
  echo "The next cycle is $((left / 3600)) hours away. Nothing to do."
elif [ "$left" -gt "$LONGEST" ]; then
  echo "The next cycle is $((left / 60)) minutes away. Waiting 5 hours, then going on in a new run."
  sleep "$LONGEST"
  gh workflow run new-cycle.yml --repo "$GITHUB_REPOSITORY" --ref main
else
  echo "The next cycle is $((left / 60)) minutes away. Waiting for it."
  sleep $((left + AFTER))
  gh workflow run publish.yml --repo "$GITHUB_REPOSITORY" --ref main
fi
