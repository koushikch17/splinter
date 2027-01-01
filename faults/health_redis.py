"""The health check for every fault, in the form virtax_runner.py asks for."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fault_machine import health


def check(copy, limit):
    return health(copy.id, limit)
