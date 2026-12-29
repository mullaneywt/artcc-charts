#!/usr/bin/env bash
# Tells the site's owner when the FAA's files, or another of the site's sources, no longer look the way
# the site expects, by opening an issue on GitHub. check-formats.yml runs this after each check.
#
#   Something changed           Opens an issue that lists it, assigned to the owner.
#   The list is different now   Puts the new list in that issue, and adds a comment.
#   The list is the same        Does nothing, so there is no message every day.
#   All is well again           Closes the issue with a comment.
#   The FAA did not answer      Does nothing. The next day's check tries again.
#
# check-formats.yml passes in: STATUS (how the check ended: FINE, CHANGED or NOT_REACHED in
# artcc_charts/check_formats.py, or nothing if it never ran), REPORT (the file that lists what changed),
# RUN_URL (the run's log) and OWNER (who to assign). "gh" is GitHub's command line tool.
# tests/test_report_formats.py tries each case with a stand-in for gh.
set -euo pipefail

TITLE="A data source of the site may have changed"
export TITLE

# The open issue with this title, as its number and then its text. Only one that a workflow opened
# counts, because anyone can open one with the same title.
issues=$(gh api --paginate "repos/$GITHUB_REPOSITORY/issues?state=open&per_page=100" \
  --jq '.[] | select(.user.login == "github-actions[bot]" and .title == env.TITLE) | "\(.number)\n\(.body)"')
number=${issues%%$'\n'*}

case "${STATUS:-}" in
  0)
    if [ -n "$number" ]; then
      gh issue close "$number" --comment "The FAA's files and the other sources are as the site expects again: $RUN_URL"
    fi
    exit ;;
  3)
    echo "::warning::The FAA's server could not be reached, so its files were not checked. The next run tries again."
    exit ;;
esac

if [ -s "$REPORT" ]; then
  # Four spaces make it a block of code, so nothing in a source's text turns into a link or a mention.
  list=$(head -n 40 "$REPORT" | cut -c 1-1000 | sed 's/^/    /')
else
  list="    The check itself stopped with an error. The log shows it."
fi

body="The daily check of the FAA's files and the site's other sources found something that this site does not expect:

$list

For the FAA's charts and airport data, the check looks at the coming cycle's files as soon as they are posted, so the site that is online is often not affected yet. The log says which cycle each file is from. VATSIM, the weather page and the maps are used live, so there a change already shows on the site.

- Log: $RUN_URL
- To see it on your own computer: \`python -m artcc_charts.check_formats\`

MAINTAINING.md says what to do under \"If a data source changes\". This issue closes by itself once the check finds nothing."

if [ -z "$number" ]; then
  new=$(gh issue create --title "$TITLE" --body "$body") # prints the address, which ends in the number
  # Assigned people are notified even if they do not watch the repository. Not vital, so a failure here is ignored.
  gh issue edit "${new##*/}" --add-assignee "$OWNER" || true
elif [[ "${issues//$'\r'/}" == *$'\n\n'"$list"$'\n\n'* ]]; then
  echo "Issue $number has the same list already, so there is nothing to add."
else
  gh issue edit "$number" --body "$body"
  gh issue comment "$number" --body "The list has changed, and is updated above: $RUN_URL"
fi
