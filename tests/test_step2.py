import os

import pandas as pd
import pytest
import yaml

from scripts.step2_plot_and_cross_sections import load_csv_folder, run_step2


@pytest.mark.parametrize("legacy_manifest_paths", [False, True])
def test_step2_loads_current_csv_schema_and_saves_plots_in_run_folder(
    tmp_path, legacy_manifest_paths
):
    csv_folder = tmp_path / "csv-run"
    csv_folder.mkdir()

    raw_rows = []
    peak_rows = []
    for sample_type in ("Ent", "Exit"):
        for x in (0.0, 1.0):
            for y in (0.0, 1.0):
                sample = f"{sample_type}_X{x:.2f}_Y{y:.2f}"
                raw_rows.extend(
                    [
                        {
                            "X_um": x,
                            "Y_um": y,
                            "RamanShift": shift,
                            "Intensity": 10.0,
                            "Sample": sample,
                            "CoordType": "XY",
                        }
                        for shift in (597.0, 1640.0)
                    ]
                )
                peak_rows.extend(
                    [
                        {
                            "Sample": sample,
                            "Amplitude": 1.0,
                            "Peak": peak,
                            "Center": peak,
                            "Sigma": 1.0,
                            "Gamma": 1.0,
                            "PeakArea": area,
                        }
                        for peak, area in ((597.0, 2.0 + x + y), (1640.0, 4.0))
                    ]
                )

    raw_path = csv_folder / "raw.csv"
    processed_path = csv_folder / "processed.csv"
    peaks_path = csv_folder / "peaks.csv"
    ratios_path = csv_folder / "ratios.csv"
    raw_df = pd.DataFrame(raw_rows)
    raw_df.to_csv(raw_path, index=False)
    raw_df.assign(RawIntensity=10.0, Baseline=0.0).to_csv(processed_path, index=False)
    pd.DataFrame(peak_rows).to_csv(peaks_path, index=False)
    pd.DataFrame(
        [
            {
                "Sample": "Ent_X0.00_Y0.00",
                "Peak1": 597,
                "Peak2": 1640,
                "Ratio": 0.5,
                "Area1": 2.0,
                "Area2": 4.0,
            }
        ]
    ).to_csv(ratios_path, index=False)

    def manifest_path(path):
        if legacy_manifest_paths:
            return os.path.join("csv_output", "previous-run", path.name)
        return path.name

    manifest = {
        "analysis_type": "positional_entexit",
        "is_positional": True,
        "raw_spectra": manifest_path(raw_path),
        "processed_spectra": manifest_path(processed_path),
        "ratios": manifest_path(ratios_path),
        "peak_ranges": [{"range": "range1", "file": manifest_path(peaks_path)}],
    }
    with open(csv_folder / "manifest.yaml", "w", encoding="utf-8") as file:
        yaml.safe_dump(manifest, file)
    config = {
        "entexit_pairs": [["Ent", "Exit"]],
        "ratios": [[597, 1640]],
        "peaks": {"tolerance": 2, "intensity_threshold": 0},
        "plotting": {"mappingmode": "pixel"},
    }
    with open(csv_folder / "processing_config.yaml", "w", encoding="utf-8") as file:
        yaml.safe_dump(config, file)

    loaded = load_csv_folder(csv_folder)
    assert len(loaded["df_raw"]) == len(raw_rows)
    assert len(loaded["df_proc"]) == len(raw_rows)
    assert len(loaded["df_peaks"]) == len(peak_rows)
    assert len(loaded["df_ratios"]) == 1

    run_step2(csv_folder)

    png_files = list((csv_folder / "plots").glob("*.png"))
    assert len(png_files) == 1
