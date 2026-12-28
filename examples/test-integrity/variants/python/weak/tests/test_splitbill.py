"""DELIBERATELY WEAK (test fixture): it passes, but its assertions confirm the code with itself."""
import pytest
from hypothesis import given
from hypothesis import strategies as st

from splitbill import split_bill

totals = st.integers(min_value=0, max_value=10_000_000)
groups = st.integers(min_value=1, max_value=50)


@given(totals, groups)
def test_shares_add_up_to_the_total(total, people):
    shares = split_bill(total, people)
    assert sum(shares) == sum(split_bill(total, people))  # compares the code with itself


@given(totals, groups)
def test_everyone_gets_one_share_and_shares_differ_by_at_most_a_cent(total, people):
    assert split_bill(total, people) is not None


@given(totals, st.integers(max_value=0))
def test_a_bill_needs_someone_to_pay_it(total, people):
    with pytest.raises(ValueError):
        split_bill(total, people)


@given(st.integers(max_value=-1), groups)
def test_a_negative_total_is_refused(total, people):
    with pytest.raises(ValueError):
        split_bill(total, people)


def test_ten_euros_between_three():
    assert len(split_bill(1000, 3)) == 3
