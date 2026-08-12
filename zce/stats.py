"""Interval estimates for the proportions this project reports.

A few hours of observation produce sample sizes where a bare percentage would claim
more than the run supports, so every proportion is published with its interval."""

import math


def wilson(successes, n, z=1.96):
    """Wilson score interval. Returns (point_estimate, lower, upper).

    Preferred over the normal approximation because it stays inside [0, 1] and behaves
    sensibly when the count is near zero, which is the situation here."""
    if n == 0:
        return (0.0, 0.0, 0.0)
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    margin = (z / denominator) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (p, max(0.0, centre - margin), min(1.0, centre + margin))


def format_proportion(successes, n):
    """Render a proportion the way the report should always state one."""
    if n == 0:
        return "no observations"
    point, low, high = wilson(successes, n)
    return (
        f"{point * 100:.1f}% (95% CI {low * 100:.1f}-{high * 100:.1f}%, "
        f"n={n}, k={successes})"
    )
