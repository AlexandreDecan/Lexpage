#!/bin/bash
set -euo pipefail

# Use the frozen base suite: the security mirror may retain stale package indexes.
printf 'deb http://deb.debian.org/debian bullseye main\n' > /etc/apt/sources.list
for source in /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
  if [ -f "$source" ]; then
    : > "$source"
  fi
done

if ! apt-get -o APT::Update::Error-Mode=any update; then
  printf 'deb http://archive.debian.org/debian bullseye main\ndeb http://archive.debian.org/debian-security bullseye-security main\n' > /etc/apt/sources.list
  printf 'Acquire::Check-Valid-Until "false";\n' > /etc/apt/apt.conf.d/99archive
  apt-get -o APT::Update::Error-Mode=any update
fi
