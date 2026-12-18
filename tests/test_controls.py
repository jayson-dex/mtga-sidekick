import pytest

from sidekick.controls import value_at


@pytest.mark.parametrize("x, value", [(-50, 6), (10, 6), (100, 18), (190, 30), (999, 30)])
def test_slider_value_under_the_mouse(x, value):
    assert value_at(x, 200, 20, 6, 30) == value
