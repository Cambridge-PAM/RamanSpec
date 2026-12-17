import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from PIL import Image

from src.visualisation.save import save_plot
from src.visualisation.mapping import (
    build_difference_map,
    build_ratio_map_from_df,
    extract_cross_section_at_y,
    plot_cross_section,
    plot_cross_section_comparison,
    plot_map,
    plot_split_map,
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


def test_cross_section_and_maps_share_physical_x_scale_and_square_cross_section():
    map_data = np.array(
        [[x, y, x + y] for x in (10.0, 15.0, 25.0) for y in (8.0, 10.0, 12.0, 14.0)]
    )
    diff = build_difference_map(map_data, map_data)
    split = plot_split_map(map_data, map_data, "Split")
    cross = plot_cross_section(map_data)
    difference = plot_map(
        diff, "Difference", x_pixel_coordinates=np.unique(map_data[:, 0])
    )
    try:
        split_ax, cross_ax, diff_ax = split.axes[0], cross.axes[0], difference.axes[0]
        for ax in (split_ax, cross_ax, diff_ax):
            assert np.allclose(ax.get_xlim(), [7.5, 30.0])
        for ax in (split_ax, diff_ax):
            x_steps = np.diff(ax.get_xticks())
            y_steps = np.diff(ax.get_yticks())
            assert np.allclose(x_steps, x_steps[0])
            assert np.allclose(y_steps, x_steps[0])
        assert np.allclose(split_ax.get_ylim(), [15.0, 7.0])
        assert np.allclose(diff_ax.get_ylim(), split_ax.get_ylim())
        assert split_ax.get_ylabel() == "Y / Z (µm)"
        assert np.allclose(cross_ax.get_ylim(), [0, 2.8])
        assert np.allclose(cross_ax.lines[0].get_xdata(), [10.0, 15.0, 25.0])
        assert np.allclose(
            split_ax.collections[0].get_coordinates()[0, :, 0],
            [7.5, 12.5, 20.0, 30.0],
        )
        assert np.allclose(
            split_ax.collections[0].get_coordinates()[:, 0, 1],
            [7.0, 9.0, 11.0, 13.0, 15.0],
        )
        cross.canvas.draw()
        bounds = cross_ax.get_window_extent()
        assert np.isclose(bounds.width, bounds.height)
    finally:
        plt.close(split)
        plt.close(cross)
        plt.close(difference)


def test_split_map_rejects_mismatched_physical_x_coordinates(capsys):
    lower = np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 2.0]])
    upper = np.array([[0.0, 0.0, 1.0], [2.0, 0.0, 2.0]])

    assert plot_split_map(lower, upper, "Split") is None
    assert "X coordinates differ" in capsys.readouterr().out


def test_split_map_rejects_mismatched_physical_y_coordinates(capsys):
    lower = np.array([[0.0, 5.0, 1.0], [0.0, 10.0, 2.0]])
    upper = np.array([[0.0, 5.0, 1.0], [0.0, 15.0, 2.0]])

    assert plot_split_map(lower, upper, "Split") is None
    assert "Y coordinates differ" in capsys.readouterr().out


def test_cross_section_selects_physical_y_not_pixel_index():
    map_data = np.array([[1.0, y, y] for y in (0.0, 5.0, 10.0, 15.0, 25.0)])

    cross_section, found = extract_cross_section_at_y(map_data, y_value=10)

    assert found
    assert np.isclose(cross_section[0, 1], 7.5)


def test_cross_section_at_zero_uses_nearest_remaining_pixels():
    map_data = np.array([[1.0, y, y / 10] for y in (2.0, 4.0, 6.0, 8.0, 20.0)])

    fig = plot_cross_section(map_data, y_value=0)
    try:
        assert np.allclose(fig.axes[0].lines[0].get_ydata(), [0.5])
        assert "to 0.0 µm" in fig.axes[0].get_title()
        assert np.allclose(fig.axes[0].get_ylim(), [0, 2.8])
    finally:
        plt.close(fig)


def test_cross_section_saved_on_square_canvas(tmp_path, monkeypatch):
    map_data = np.array([[x, y, x + y] for x in (10.0, 15.0) for y in (9.0, 10.0)])
    with plt.rc_context(
        {"font.family": "sans-serif", "font.sans-serif": ["Arial"], "font.size": 25}
    ):
        fig = plot_cross_section(
            map_data,
            title="TEP_Ent / TEP_Exit: 597 / 1640\nPeak Ratio\nEnt (Y=10)",
        )
        try:
            original_savefig = fig.savefig
            label_bounds = {}

            def savefig_with_label_check(path, *args, **kwargs):
                fig.canvas.draw()
                label_bounds[path.suffix] = (
                    fig.axes[0]
                    .yaxis.label.get_window_extent(fig.canvas.get_renderer())
                    .bounds
                )
                return original_savefig(path, *args, **kwargs)

            monkeypatch.setattr(fig, "savefig", savefig_with_label_check)
            fig.canvas.draw()
            title_bounds = fig.axes[0].title.get_window_extent(
                fig.canvas.get_renderer()
            )
            canvas_width, canvas_height = fig.canvas.get_width_height()
            assert 0 <= title_bounds.x0 < title_bounds.x1 <= canvas_width
            assert 0 <= title_bounds.y0 < title_bounds.y1 <= canvas_height
            save_plot(
                fig,
                "test",
                "cross_section",
                base_folder=tmp_path,
                tight_bbox=False,
                reflow_pdf=False,
                pdf=True,
            )
            for bounds in label_bounds.values():
                x, y, width, height = bounds
                assert 0 < x < x + width < canvas_width
                assert 0 < y < y + height < canvas_height
            assert set(label_bounds) == {".png", ".pdf"}
            assert (tmp_path / "test" / "test__cross_section.pdf").is_file()
            with Image.open(tmp_path / "test" / "test__cross_section.png") as image:
                assert image.width == image.height
        finally:
            plt.close(fig)


def test_cross_section_font_sizes_match_maps():
    map_data = np.array([[x, y, x + y] for x in (10.0, 15.0) for y in (9.0, 10.0)])
    with plt.rc_context(
        {"font.family": "sans-serif", "font.sans-serif": ["Arial"], "font.size": 25}
    ):
        map_fig = plot_map(map_data, "Map", label="Ratio")
        single_cross_fig = plot_cross_section(map_data, label="Ratio")
        comparison_fig = plot_cross_section_comparison(
            [("Sample", map_data, "tab:blue")], label="Ratio"
        )
        try:
            map_ax = map_fig.axes[0]
            map_ax.legend(["Map"])
            for cross_ax in (single_cross_fig.axes[0], comparison_fig.axes[0]):
                assert (
                    cross_ax.xaxis.label.get_fontsize()
                    == map_ax.xaxis.label.get_fontsize()
                )
                assert (
                    cross_ax.yaxis.label.get_fontsize()
                    == map_ax.yaxis.label.get_fontsize()
                )
                for axis_name in ("xaxis", "yaxis"):
                    map_tick = getattr(map_ax, axis_name).get_major_ticks()[0]
                    cross_tick = getattr(cross_ax, axis_name).get_major_ticks()[0]
                    assert (
                        cross_tick.label1.get_fontsize()
                        == map_tick.label1.get_fontsize()
                    )
            assert all(
                cross_text.get_fontsize() == map_text.get_fontsize()
                for cross_text, map_text in zip(
                    comparison_fig.axes[0].get_legend().get_texts(),
                    map_ax.get_legend().get_texts(),
                )
            )
        finally:
            plt.close(map_fig)
            plt.close(single_cross_fig)
            plt.close(comparison_fig)
