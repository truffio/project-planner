"""Pytest configuration and fixtures."""

import os
import tempfile

from hypothesis import settings

# The viewer service remembers recent projects in the user's settings folder and can open the
# system's folder dialog: never during tests (also for the services the tests start).
os.environ["PLANNER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="planner-test-config-")
os.environ["PLANNER_NO_PICKER"] = "1"

# Register Hypothesis profiles
settings.register_profile("dev", max_examples=50)
settings.register_profile("ci", max_examples=500, deadline=None)

# Load profile from environment variable, default to 'dev'
profile = os.environ.get("HYPOTHESIS_PROFILE", "dev")
settings.load_profile(profile)
