"""The measure of module/live/cost.py, loaded by its path: this folder has a cost.py too."""
import importlib.util
import os

place = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'module', 'live', 'cost.py')
spec = importlib.util.spec_from_file_location('live_cost', place)
live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live)
measured = live.measured
