"""ML scoring stage for Photomation.

A small set of scorers behind one interface, so the evaluation harness can run
any of them - classical, ML, or a fusion - over the same photos and compare
them fairly. Nothing here is imported by the main app or the plain CLI; it is
optional, installed from requirements-ml.txt.
"""
