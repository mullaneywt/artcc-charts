"""Tests that need no network. Run them with: python -m unittest

    sample.py            Made-up FAA files that the tests share. Not a test itself
    test_aircraft.py     aircraft.csv, and the files the tools load
    test_build.py        Cycle dates, reading FAA files, the checks and the build command
    test_fetch.py        Downloads, against a small web server on this machine
    test_offline.py      Offline copies (--offline)
    test_report.py       The failure report that the publish workflow opens on GitHub
    test_single_site.py  The sites for one center, such as zdv/
    test_swap.py         Replacing the old site safely

To run one file: python -m unittest tests.test_build
To run one test: python -m unittest tests.test_build.CycleTest.test_known_cycles

Many tests use mock.patch, which swaps a function or a value for a stand-in while the `with`
block runs, such as a download that never touches the network. Nothing here tests the browser code.
"""
