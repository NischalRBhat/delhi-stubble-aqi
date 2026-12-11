import math

import pytest

from aqi.naqi import CATEGORIES, category, category_name


@pytest.mark.parametrize(
    ("pm", "name"),
    [
        (0, "Good"), (30, "Good"), (30.01, "Satisfactory"), (31, "Satisfactory"),
        (60, "Satisfactory"), (61, "Moderate"), (90, "Moderate"), (91, "Poor"), (120, "Poor"),
        (121, "Very Poor"), (250, "Very Poor"), (250.01, "Severe"), (999, "Severe"),
    ],
)  # fmt: skip
def test_boundaries(pm, name):
    assert category_name(pm) == name


@pytest.mark.parametrize("pm", [None, math.nan, -1])
def test_missing_or_invalid(pm):
    assert category(pm) is None


def test_categories_ordered_with_colours():
    uppers = [c.upper for c in CATEGORIES]
    assert uppers == sorted(uppers) and math.isinf(uppers[-1])
    assert all(c.colour.startswith("#") and len(c.colour) == 7 for c in CATEGORIES)
