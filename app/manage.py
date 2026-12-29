#!/usr/bin/env python
import multiprocessing
import sys

if __name__ == "__main__":
    from django.core.management import execute_from_command_line

    # Since Python 3.14, processes are started with "forkserver" by default on Linux. Django 5.2 does not support it:
    # "test --parallel" would use a single process, and "test --parallel N" would fail (AppRegistryNotReady).
    if sys.argv[1:2] == ["test"] and multiprocessing.get_start_method() == "forkserver":
        multiprocessing.set_start_method("fork", force=True)

    execute_from_command_line(sys.argv)
