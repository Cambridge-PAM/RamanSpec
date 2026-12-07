import numpy as np
import pandas as pd

from src.visualisation.mapping import (
    build_ratio_map_from_df,
    extract_cross_section_at_y,
)


def test_build_ratio_map_from_df_uses_positional_coordinates_not_spectrum_arrays():
    df_peaks = pd.DataFrame(
        [
            {"Sample": "A_X1.00_Y2.00", "Peak": 681.0, "PeakArea": 5.0},
            {"Sample": "A_X1.00_Y2.00", "Peak": 1720.0, "PeakArea": 10.0},
        ]
    )

    df_spectrum = pd.DataFrame(
        {
            "Sample": ["A_X1.00_Y2.00"] * 4,
            "RamanShift": [600.0, 650.0, 1700.0, 1750.0],
            "Intensity": [100.0, 200.0, 300.0, 400.0],
        }
    )

    map_data, coord_type = build_ratio_map_from_df(
        df_peaks,
        ratio_pair=(1720.0, 681.0),
        tolerance=2.0,
        df_spectrum=df_spectrum,
        intensity_threshold=100,
    )

    assert coord_type == "XY"
    assert map_data.shape == (1, 3)
    assert np.allclose(map_data[0, :2], [1.0, 2.0])
    assert np.isclose(map_data[0, 2], 2.0)


def test_extract_cross_section_at_y_averages_four_nearest_pixels_per_x():
    map_data = np.array(
        [
            [2.0, 13.0, 110.0],
            [1.0, 11.0, 8.0],
            [2.0, 9.0, 14.0],
            [1.0, 8.0, 2.0],
            [2.0, 10.0, 16.0],
            [1.0, 13.0, 100.0],
            [2.0, 11.0, 18.0],
            [1.0, 9.0, 4.0],
            [1.0, 10.0, 6.0],
            [2.0, 8.0, 12.0],
            [3.0, 10.0, 20.0],
            [3.0, 9.0, 10.0],
        ]
    )

    cross_section, found = extract_cross_section_at_y(map_data, y_value=10.0)

    assert found
    assert np.allclose(cross_section[:, :2], [[1.0, 5.0], [2.0, 15.0], [3.0, 15.0]])
    expected_standard_errors = [
        np.std([2.0, 4.0, 6.0, 8.0], ddof=1) / np.sqrt(4),
        np.std([12.0, 14.0, 16.0, 18.0], ddof=1) / np.sqrt(4),
        np.std([10.0, 20.0], ddof=1) / np.sqrt(2),
    ]
    assert np.allclose(cross_section[:, 2], expected_standard_errors)
