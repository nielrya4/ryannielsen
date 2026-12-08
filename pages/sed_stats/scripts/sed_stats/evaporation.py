"""
Correcting a water sample for evaporation by sliding it back along its evaporation line.

Evaporation (or evapotranspiration, ET) enriches a water in the heavy isotopes. On a plot of δ²H
against δ¹⁸O the water moves up and to the right along a line of a roughly known slope (about 4 to 6
for open water, 2 to 4 for leaves and soils), away from the water it started as. That starting water
lies on a meteoric water line, so sliding a sample back down its evaporation line until it meets the
water line gives the composition it had before evaporation: the composition to put through a mixing
model of the end members (rain, snow) it was made from.

Everything is in the plot's own units, so a slope is δ²H per δ¹⁸O.
"""
import math

PARALLEL = 1e-9          # how close two slopes may be before the lines are called parallel


def slide_to_line(x, y, slope, line_slope, line_intercept):
    """
    Slide (x, y) along the line of the given slope until it meets y = line_slope * x + line_intercept.

    Returns:
        (x, y) of the meeting point

    Raises:
        ValueError: if the two slopes are equal, so the sample never reaches the line
    """
    denominator = slope - line_slope
    if abs(denominator) <= PARALLEL * max(1.0, abs(slope), abs(line_slope)):
        raise ValueError("The evaporation slope equals the water line's slope, so a sample slid "
                         "along it never reaches the line.")
    x_new = (line_intercept - y + slope * x) / denominator
    return x_new, y + slope * (x_new - x)


def enrichment(x, x_corrected):
    """How far evaporation moved a sample to the right of where it started, in x. Negative if the
    slide had to go forward, which evaporation does not do: the sample lies on the wrong side of the line."""
    return x - x_corrected


def finite_pairs(xs, ys):
    """The (x, y) pairs of which both are finite numbers."""
    return [(float(x), float(y)) for x, y in zip(xs, ys)
            if x is not None and y is not None and math.isfinite(float(x)) and math.isfinite(float(y))]
