"""A slow machine must not fail a property: time limits say nothing about requirement SPLIT-1."""
from hypothesis import settings

settings.register_profile("sample", deadline=None)
settings.load_profile("sample")
