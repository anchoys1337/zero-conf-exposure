from zce.stats import format_proportion, wilson


def test_wilson_zero_sample_is_empty_interval():
    assert wilson(0, 0) == (0.0, 0.0, 0.0)


def test_wilson_point_estimate_is_the_raw_proportion():
    point, _, _ = wilson(25, 100)
    assert point == 0.25


def test_wilson_brackets_the_estimate():
    point, low, high = wilson(25, 100)
    assert low < point < high


def test_wilson_known_value():
    # 25/100 at 95% confidence is 0.1755 to 0.3430 in the standard reference
    _, low, high = wilson(25, 100)
    assert round(low, 3) == 0.175
    assert round(high, 3) == 0.343


def test_wilson_narrows_as_sample_grows():
    _, low_small, high_small = wilson(25, 100)
    _, low_large, high_large = wilson(2500, 10000)
    assert (high_large - low_large) < (high_small - low_small)


def test_wilson_stays_inside_zero_to_one():
    _, low, high = wilson(0, 5)
    assert low >= 0.0
    assert high <= 1.0
    _, low, high = wilson(5, 5)
    assert low >= 0.0
    assert high <= 1.0


def test_format_proportion_shows_sample_size_and_interval():
    text = format_proportion(25, 100)
    assert "25.0%" in text
    assert "n=100" in text
    assert "17.5" in text and "34.3" in text


def test_format_proportion_handles_empty_sample():
    assert format_proportion(0, 0) == "no observations"
