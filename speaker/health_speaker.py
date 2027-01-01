"""The health check of the speaker machine, in the form virtax_runner.py asks for."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from speaker_machine import health


def check(copy, limit):
    return health(copy.id, limit)
