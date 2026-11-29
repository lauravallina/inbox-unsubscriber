#!/bin/bash
# Double-click this file in Finder to start Inbox Unsubscriber.

# Work in the folder this file is in, whatever it's called.
cd "$(dirname "$0")" || exit 1
export PYTHONWARNINGS=ignore
clear

finish() {
  echo
  read -r -p "Press Return to close this window. "
  exit "$1"
}

# 1. Python
if ! python3 -c "" >/dev/null 2>&1; then
  echo "This tool needs Python, which comes with Apple's free developer tools."
  echo "A window may pop up asking to install them. Click Install."
  echo "When it's done, double-click Start Unsubscriber again."
  xcode-select --install >/dev/null 2>&1
  finish 1
fi

# 2. Google's helper libraries (only the first time)
if ! python3 -c "import googleapiclient, google_auth_oauthlib" >/dev/null 2>&1; then
  echo "First time setup: installing what this tool needs. This takes about a minute..."
  if ! python3 -m pip install --user --quiet --disable-pip-version-check -r requirements.txt >/dev/null 2>&1; then
    echo
    echo "The install didn't work. Check your internet connection and try again."
    finish 1
  fi
  echo "Done."
fi

# 3. Run
python3 unsubscribe.py
finish $?
