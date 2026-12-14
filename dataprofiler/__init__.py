"""data-profiler: understand a messy customer data dump fast, without it leaving the laptop."""
from dataprofiler.narrate import narrate
from dataprofiler.profile import profile, profile_file

__all__ = ["profile", "profile_file", "narrate"]
