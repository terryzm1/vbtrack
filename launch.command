#!/bin/zsh
cd -- "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
  print "Set up the project .venv first. See README.md."
  read "reply?Press Enter to close."
  exit 1
fi
exec .venv/bin/python app.py
