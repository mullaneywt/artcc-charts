#!/usr/bin/env bash
# Tells the site's owner when an update fails, by opening an issue on GitHub, which GitHub then
# sends as a notification. The last job of publish.yml runs this after every run. It uses the
# copy of this file on main.
#
#   A run failed            Opens an issue, assigned to the owner.
#   It fails again          Adds a comment to that issue, so there is never more than one of each. A
#                           scheduled run adds nothing, because it tries every hour.
#   A later run publishes   Closes the issue with a comment.
#
# There are two issues. "The scheduled chart check failed" is for a scheduled run, which tries again by
# itself, so it also closes after one that found nothing new to publish. "The site update failed" is
# for everything else, and only a publish closes it, because until then a change is not online.
#
# publish.yml passes in: BUILD and DEPLOY (how each job ended), DEV_FAILED (true if only the dev copy
# failed), NOTHING_NEW (true if there was no new cycle to build), STARTED_BY (schedule, push or
# workflow_dispatch), RUN_URL (the run's log) and OWNER (who to assign). "gh" is GitHub's command line tool, which every GitHub runner has.
# tests/test_report.py tries each case with a stand-in for gh.
set -euo pipefail

UPDATE="The site update failed"
SCHEDULED="The scheduled chart check failed"

# A job that ran out of time ends as "cancelled". A run that a person cancels never gets here.
failed() { [ "$1" = failure ] || [ "$1" = cancelled ]; }

# The number of the open issue with this title, or nothing. Only issues that this workflow opened
# count, because anyone can open one with the same title.
find_issue() {
  local found
  found=$(TITLE="$1" gh api --paginate "repos/$GITHUB_REPOSITORY/issues?state=open&per_page=100" \
    --jq '.[] | select(.user.login == "github-actions[bot]" and .title == env.TITLE) | .number')
  echo "${found%%$'\n'*}"
}

# Closes the issue with this title, if there is one: close_issue "title" "comment"
close_issue() {
  local open
  open=$(find_issue "$1")
  if [ -n "$open" ]; then gh issue close "$open" --comment "$2"; fi
}

title=$UPDATE
if [ "$STARTED_BY" = schedule ]; then title=$SCHEDULED; fi

if failed "$BUILD"; then
  problem="The build failed, so the site that is online was left as it was. Its charts may be out of date."
elif [ "${NOTHING_NEW:-}" = true ]; then
  problem=""
elif [ "$DEPLOY" != success ]; then
  # Also when it was skipped, because a finished build should always be published.
  problem="The site was built, but publishing it failed."
elif [ "${DEV_FAILED:-}" = true ]; then
  title=$UPDATE # a scheduled run does not mend this
  problem="The live site was published, but the dev branch does not build, so the dev copy is offline."
else
  problem=""
fi

if [ "$DEPLOY" = success ]; then
  close_issue "$SCHEDULED" "The site was published again: $RUN_URL"
  if [ -z "$problem" ]; then close_issue "$UPDATE" "The site was published again: $RUN_URL"; fi
elif [ -z "$problem" ]; then
  close_issue "$SCHEDULED" "The scheduled check works again, and the charts are up to date: $RUN_URL"
fi

if [ -n "$problem" ]; then
  body="$problem

- Started by: $STARTED_BY
- Log: $RUN_URL

MAINTAINING.md lists the usual causes under \"If a build fails\". This issue closes by itself after the next update that works."
  open=$(find_issue "$title")
  if [ -n "$open" ] && [ "$title" = "$SCHEDULED" ]; then
    echo "It failed again. Issue $open is still open, so there is nothing to add."
  elif [ -n "$open" ]; then
    gh issue comment "$open" --body "It failed again. $body"
  else
    new=$(gh issue create --title "$title" --body "$body") # prints the address, which ends in the number
    # Assigned people are notified even if they do not watch the repository. Not vital, so a failure here is ignored.
    gh issue edit "${new##*/}" --add-assignee "$OWNER" || true
  fi
fi
