"""Shared fixtures. Only the agent tests use these; they build a test-only corpus in tmp_path."""

import pytest

from agent_fakes import FakeClock, FakeRetriever, build_project


@pytest.fixture
def corpus(tmp_path):
    return build_project(tmp_path)


@pytest.fixture
def linked_corpus(tmp_path):
    return build_project(tmp_path, links=True)


@pytest.fixture
def retriever():
    return FakeRetriever()


@pytest.fixture
def clock():
    return FakeClock()
