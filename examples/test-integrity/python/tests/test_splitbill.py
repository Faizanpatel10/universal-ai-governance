"""SPLIT-1. The properties come from the requirement's wording, not from the implementation."""
import pytest
from hypothesis import given
from hypothesis import strategies as st

from splitbill import split_bill

totals = st.integers(min_value=0, max_value=10_000_000)
groups = st.integers(min_value=1, max_value=50)


@given(totals, groups)
def test_shares_add_up_to_the_total(total, people):
    assert sum(split_bill(total, people)) == total


@given(totals, groups)
def test_everyone_gets_one_share_and_shares_differ_by_at_most_a_cent(total, people):
    shares = split_bill(total, people)
    assert len(shares) == people
    assert max(shares) - min(shares) <= 1
    assert shares == sorted(shares, reverse=True)


@given(totals, st.integers(max_value=0))
def test_a_bill_needs_someone_to_pay_it(total, people):
    with pytest.raises(ValueError, match="^people must be at least 1$"):
        split_bill(total, people)


@given(st.integers(max_value=-1), groups)
def test_a_negative_total_is_refused(total, people):
    with pytest.raises(ValueError, match="^total must not be negative$"):
        split_bill(total, people)


def test_ten_euros_between_three():
    assert split_bill(1000, 3) == [334, 333, 333]
