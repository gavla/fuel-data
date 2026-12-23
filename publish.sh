#!/bin/bash
# Runs on Gavin's Mac every 30 minutes (launchd com.gc-dev.fueldata): fetches every UK forecourt's prices from
# Fuel Finder (it only answers UK connections, not GitHub's servers) and publishes prices.json to the "data" branch,
# which GitHub Pages serves at https://gavla.github.io/fuel-data/prices.json. The branch keeps a single commit.
set -e
cd "$(dirname "$0")"
/usr/bin/python3 build.py || /Library/Frameworks/Python.framework/Versions/3.8/bin/python3 build.py
PAGES="$HOME/.gcdev/fuel-pages"
if [ ! -d "$PAGES/.git" ]; then
  git clone -q https://github.com/gavla/fuel-data.git "$PAGES"
  cd "$PAGES"; git checkout -q --orphan data; git rm -rqf . 2>/dev/null || true
else
  cd "$PAGES"; git checkout -q data 2>/dev/null || true
fi
cp "$OLDPWD/out/prices.json" "$PAGES/prices.json"
touch .nojekyll
git add prices.json .nojekyll
git -c user.name="fuel-data bot" -c user.email="actions@users.noreply.github.com" commit -q --amend -m "Latest UK fuel prices" 2>/dev/null \
  || git -c user.name="fuel-data bot" -c user.email="actions@users.noreply.github.com" commit -q -m "Latest UK fuel prices"
git push -q -f origin data
echo "$(date '+%Y-%m-%d %H:%M') published"
