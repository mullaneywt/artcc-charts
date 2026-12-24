#!/usr/bin/env bash
# Downloads build.json, the summary of the site that is online: its cycle, and how many airports and
# charts each center has. publish.yml runs this before a build, to see if there is a new cycle and
# to compare the new number of charts with. The site itself is the only record of what is published.
#
#   get-live-summary.sh ADDRESS FILE
#
# If nothing is published at that address yet, it writes no file, and the build then has nothing to
# compare with. For any other answer it stops with an error, so that a site is never replaced
# without the comparison. tests/test_live_summary.py tries each case.
set -euo pipefail

new="$2.new"
trap 'rm -f "$new"' EXIT

# The part after the ? asks for a fresh copy, not one that was kept on the way. GitHub's servers
# keep a file for 10 minutes.
curl_options=(--silent --show-error --location --proto '=http,https' --proto-redir '=https'
  --max-filesize 1048576 --max-time 30 --retry "${RETRIES:-5}" --retry-connrefused)
status=$(curl "${curl_options[@]}" --output "$new" --write-out '%{http_code}' \
  "${1%/}/build.json?at=$(date +%s)")

# What a summary must be for the build to compare with it: a cycle as text, and for each center
# counts that are whole numbers of 0 or more. The build sets aside a summary with anything else and
# goes on without the comparison (see is_summary in __main__.py), so such a file must stop here.
# A count that is missing is fine, because older builds wrote fewer of them.
is_summary='
  def count: . == null or (type == "number" and . >= 0 and . == floor);
  (.cycle | type) == "string" and (.centers | type) == "object"
  and ([.centers[] | type == "object" and (.charts | count) and (.airports | count)] | all)'

if [ "$status" = 404 ]; then
  # A missing summary on an existing site must not skip the previous-cycle checks.
  root_status=$(curl "${curl_options[@]}" --output /dev/null --write-out '%{http_code}' "${1%/}/")
  if [ "$root_status" != 404 ]; then
    echo "::error::The site exists or cannot be checked, but its build summary is missing (root HTTP status $root_status)"
    exit 1
  fi
  echo "Nothing is published at $1 yet"
elif [ "$status" = 200 ] && jq --exit-status "$is_summary" "$new" > /dev/null; then
  mv "$new" "$2"
  echo "Cycle $(jq '.cycle' "$2") is online at $1"
else
  echo "::error::Could not read the summary of the site that is online (HTTP status $status)"
  exit 1
fi
