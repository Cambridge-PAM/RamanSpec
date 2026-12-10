"""
Step 2: Plotting and Cross-Sections
Loads CSV files from Step 1 and generates plots, cross-sections, and maps.
Can be run independently on any CSV output folder.
"""

from pathlib import Path
import os
import re
import sys
import textwrap

sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

from src.visualisation.spectra import plot
from src.visualisation.peaks import plot_all_peaks
from src.visualisation.ratios import plot_ratios
from src.visualisation.save import save_plot
from src.visualisation.plot_data import (
    spectra_data,
    peak_fit_data,
    peak_comparison_data,
    map_data_frame,
)
from src.visualisation.fitting_peaks import plot_peak_fit
from src.visualisation.peak_ratio_comparison import plot_peak_ratio_comparison

from src.visualisation.mapping import (
    build_ratio_map_from_df,
    build_peak_param_map_from_df,
    build_intensity_map,
    integrated_intensity_by_sample,
    plot_map,
    plot_split_map,
    build_difference_map,
    plot_cross_section_comparison,
)


def load_csv_folder(csv_folder_path):
    """Load all CSV files from a Step 1 output folder."""
    csv_folder = Path(csv_folder_path)

    if not csv_folder.is_dir():
        raise FileNotFoundError(f"CSV folder not found: {csv_folder}")

    # Load manifest
    manifest_path = csv_folder / "manifest.yaml"
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"Manifest not found in {csv_folder}. This doesn't appear to be a valid Step 1 output folder."
        )

    with open(manifest_path) as f:
        manifest = yaml.safe_load(f)

    # Load processing config
    config_path = csv_folder / "processing_config.yaml"
    if config_path.exists():
        with open(config_path) as f:
            processing_config = yaml.safe_load(f)
    else:
        processing_config = {}

    def resolve_manifest_path(path_value):
        if not path_value:
            return None

        path = Path(path_value)
        if path.is_absolute():
            candidates = [path]
        else:
            candidates = [csv_folder / path, path, csv_folder / path.name]

        for candidate in candidates:
            if candidate.is_file():
                return candidate

        raise FileNotFoundError(f"Manifest references a missing file: {path_value}")

    # Load spectra
    raw_spectra_path = resolve_manifest_path(manifest.get("raw_spectra"))
    processed_spectra_path = resolve_manifest_path(manifest.get("processed_spectra"))

    df_raw = pd.read_csv(raw_spectra_path) if raw_spectra_path else None
    df_proc = pd.read_csv(processed_spectra_path) if processed_spectra_path else None

    # Load peak results per range
    peak_data = {}
    for range_info in manifest.get("peak_ranges", []):
        range_name = range_info["range"]
        file_path = resolve_manifest_path(range_info["file"])
        peak_data[range_name] = pd.read_csv(file_path)

    # Combine all peak results
    df_peaks = (
        pd.concat(peak_data.values(), ignore_index=True)
        if peak_data
        else pd.DataFrame()
    )

    # Load ratios
    ratios_path = resolve_manifest_path(manifest.get("ratios"))
    df_ratios = pd.read_csv(ratios_path) if ratios_path else pd.DataFrame()

    return {
        "csv_folder": csv_folder,
        "manifest": manifest,
        "config": processing_config,
        "df_raw": df_raw,
        "df_proc": df_proc,
        "df_peaks": df_peaks,
        "df_ratios": df_ratios,
        "peak_data": peak_data,
    }


def merge_plotting_config(step1_config, step2_config):
    """Merge Step 1 processing config with Step 2 plotting config."""
    merged = step1_config.copy() if step1_config else {}

    if step2_config:
        for key in ["plotting", "ratios", "peaks"]:
            if key in step2_config:
                merged[key] = step2_config.get(key, merged.get(key, {}))

    return merged


def run_step2(csv_folder_path, plotting_config_path=None):
    """Main Step 2 workflow: Plot and generate cross-sections."""

    print(f"\n{'='*60}")
    print("STEP 2: PLOTTING AND CROSS-SECTIONS")
    print(f"{'='*60}\n")

    # Load data from Step 1
    print(f"📂 Loading CSV data from: {csv_folder_path}")
    data = load_csv_folder(csv_folder_path)

    df_raw = data["df_raw"]
    df_proc = data["df_proc"]
    df_peaks = data["df_peaks"]
    df_ratios = data["df_ratios"]
    manifest = data["manifest"]
    step1_config = data["config"]

    print(f"✅ Loaded {len(df_raw) if df_raw is not None else 0} raw spectra")
    print(f"✅ Loaded {len(df_peaks) if not df_peaks.empty else 0} peak results")
    print(f"✅ Loaded {len(df_ratios) if not df_ratios.empty else 0} ratios")

    # Merge configs
    plotting_config = {}
    if plotting_config_path and Path(plotting_config_path).exists():
        with open(plotting_config_path) as f:
            plotting_config = yaml.safe_load(f) or {}

    config = merge_plotting_config(step1_config, plotting_config)

    # Setup output folder (use csv_folder for plots)
    output_folder = data["csv_folder"]
    plots_folder = output_folder / "plots"
    plots_folder.mkdir(exist_ok=True)

    # Extract config settings
    focus_range = config.get("plotting", {}).get("focus_range")
    offset_step = None
    if config.get("plotting", {}).get("offset", {}).get("enabled", False):
        offset_step = config["plotting"]["offset"].get("step")

    map_mode = config.get("plotting", {}).get("mappingmode", "pixel")
    positional2D = config.get("positional2D", False)
    isPositional = manifest.get("is_positional", False)
    analysis_type = manifest.get("analysis_type", "non-positional")
    intensity_by_sample = (
        integrated_intensity_by_sample(df_raw)
        if df_raw is not None and analysis_type in {"positional", "positional_entexit"}
        else None
    )

    # Prepare save_plot function
    experiment_name = output_folder.name

    save_pdf = bool(config.get("plotting", {}).get("save_pdf", False))

    def save_plot_func(fig, plot_type, **kwargs):
        kwargs.setdefault("pdf", save_pdf)
        return save_plot(
            fig,
            "plots",
            plot_type,
            base_folder=output_folder,
            file_prefix=experiment_name,
            **kwargs,
        )

    # Get ratio configuration
    ratios_config = config.get("ratios", [])
    peaks_config = config.get("peaks", {})

    # Map limits
    map_limits_cfg = config.get("plotting", {}).get("map_limits", {})
    use_manual_map_limits = bool(map_limits_cfg.get("enabled", False))
    manual_intensity_limits = map_limits_cfg.get("intensity")
    manual_ratio_limits = map_limits_cfg.get("ratio")

    ratio_map_limits = config.get("plotting", {}).get("ratio_map_limits", {})
    ratio_multipliers = config.get("plotting", {}).get("ratio_multipliers", {})

    def get_ratio_map_limits(ratio_pair):
        ratio_key = f"{ratio_pair[0]:g}/{ratio_pair[1]:g}"
        limits = ratio_map_limits.get(ratio_key)
        if limits is not None:
            return limits[0], limits[1]
        if use_manual_map_limits and manual_ratio_limits is not None:
            return manual_ratio_limits[0], manual_ratio_limits[1]
        return None, None

    def get_ratio_multiplier(ratio_pair, sample_name):
        ratio_key = f"{ratio_pair[0]:g}/{ratio_pair[1]:g}"
        sample_base = re.split(r"_X|_R", sample_name)[0]
        return ratio_multipliers.get(ratio_key, {}).get(sample_base, 1)

    def scale_ratio_map(map_data, ratio_pair, sample_name):
        factor = get_ratio_multiplier(ratio_pair, sample_name)
        if factor != 1 and map_data.size:
            map_data[:, -1] *= factor

    # Map subset
    map_subset_cfg = config.get("plotting", {}).get("map_subset", {})
    use_map_subset = bool(map_subset_cfg.get("enabled", False))
    subset_first_n_points = map_subset_cfg.get("first_n_points")

    cross_section_cfg = config.get("plotting", {}).get("cross_sections") or {}
    use_cross_sections = bool(cross_section_cfg.get("enabled", False))
    cross_section_y = cross_section_cfg.get("y_values", [10])
    if not isinstance(cross_section_y, (list, tuple)):
        cross_section_y = [cross_section_y]
    cross_section_pixels = int(cross_section_cfg.get("n_pixels", 4))
    if cross_section_pixels < 1:
        raise ValueError("plotting.cross_sections.n_pixels must be at least 1")

    def subset_map_data(map_data, coord_type, enabled, first_n_points=None):
        if not enabled or map_data is None or len(map_data) == 0:
            return map_data

        if map_data.ndim == 1:
            ordered = map_data
        elif coord_type in {"XY", "RZ"} and map_data.shape[1] >= 3:
            ordered = map_data[np.argsort(map_data[:, 1])]
        elif coord_type == "Distance" and map_data.shape[1] >= 2:
            ordered = map_data[np.argsort(map_data[:, 0])]
        else:
            ordered = map_data

        n_points = len(ordered)

        if first_n_points is None:
            n_points = max(1, len(ordered) // 2)
        else:
            try:
                n_points = int(first_n_points)
            except (TypeError, ValueError):
                n_points = max(1, len(ordered) // 2)

        n_points = max(1, min(n_points, len(ordered)))
        return ordered[:n_points]

    # ==================== PLOTTING ====================

    if analysis_type == "non-positional" and df_raw is not None:

        print("\n📊 Generating non-positional plots...\n")

        # Raw spectra plot
        print(" - Plotting raw spectra...")
        fig_raw, style_map = plot(df_raw, focus_range=focus_range)
        plt.title("Raw Spectra")
        save_plot_func(
            fig_raw, "raw_spectra", data=spectra_data(df_raw, focus_range=focus_range)
        )

        # Processed spectra plot
        if df_proc is not None:
            print(" - Plotting processed spectra...")
            fig_proc, style_map = plot(
                df_proc,
                style_map=style_map,
                offset_step=offset_step,
                focus_range=focus_range,
                detect_peaks=True,
            )
            save_plot_func(
                fig_proc,
                "processed_spectra",
                data=spectra_data(df_proc, offset_step, focus_range),
            )

        # Peak fits (if available from non-positional analysis)
        # Note: This requires fit_outputs which we don't have from CSV.
        # For now, skip detailed peak fit plots in Step 2

        # Peak intensities
        if not df_peaks.empty:
            print(" - Plotting peak intensities...")
            fig_peaks = plot_all_peaks(df_peaks)
            save_plot_func(fig_peaks, "peak_area", data=df_peaks)

        # Ratios plot
        if not df_ratios.empty:
            print(" - Plotting ratios...")
            fig_ratio, style_map = plot_ratios(df_ratios, style_map=style_map)
            save_plot_func(fig_ratio, "ratios", data=df_ratios)

    elif analysis_type == "positional" and df_peaks is not None and not df_peaks.empty:

        print("\n🗺️  Generating positional maps...\n")

        tol = peaks_config.get("tolerance", 2)
        threshold = peaks_config.get("intensity_threshold", 100)

        # Group by base sample
        sample_groups = {}
        for sample_name in df_peaks["Sample"].unique():
            if "_X" in sample_name:
                base = sample_name.split("_X")[0]
            elif "_R" in sample_name:
                base = sample_name.split("_R")[0]
            else:
                base = sample_name

            if base not in sample_groups:
                sample_groups[base] = []
            sample_groups[base].append(sample_name)

        # Ratio maps
        for sample_name, sample_labels in sample_groups.items():
            print(f"\n Processing sample: {sample_name}")

            for ratio_pair in ratios_config:
                df_sample = df_peaks[df_peaks["Sample"].isin(sample_labels)]

                if df_raw is not None:
                    from src.visualisation.mapping import build_ratio_map_from_df

                    map_data, coord_type = build_ratio_map_from_df(
                        df_sample,
                        ratio_pair,
                        tol,
                        df_spectrum=df_raw,
                        intensity_threshold=threshold,
                        intensity_by_sample=intensity_by_sample,
                    )
                else:
                    # Fallback if raw spectrum not available
                    map_data = None
                    coord_type = "XY"

                if map_data is not None:
                    scale_ratio_map(map_data, ratio_pair, sample_name)
                    map_data = subset_map_data(
                        map_data, coord_type, use_map_subset, subset_first_n_points
                    )

                    print(
                        f"  - {sample_name}: {ratio_pair[0]}/{ratio_pair[1]} → {len(map_data)} points"
                    )

                    ratio_vmin, ratio_vmax = get_ratio_map_limits(ratio_pair)

                    fig = plot_map(
                        map_data,
                        title=f"{sample_name}: {ratio_pair[0]} / {ratio_pair[1]} Raman Shift (cm⁻¹) Peak Ratio",
                        label="Ratio",
                        plotmode=map_mode,
                        coord_type="Distance" if positional2D else coord_type,
                        vmin=ratio_vmin,
                        vmax=ratio_vmax,
                    )

                    if fig:
                        save_plot_func(
                            fig,
                            f"{sample_name}_ratio_map_{ratio_pair[0]}_{ratio_pair[1]}",
                            data=map_data_frame(map_data, coord_type, "Ratio"),
                        )

        # Peak parameter maps
        target_peaks = sorted(set([p for pair in ratios_config for p in pair]))

        for sample_name, sample_labels in sample_groups.items():
            print(f"\n Generating peak parameter maps for: {sample_name}")

            for peak in target_peaks:
                for mode in [
                    "Amplitude",
                    "Center",
                    "Sigma",
                    "Gamma",
                    "PeakArea",
                    "BaselineIntensity",
                ]:
                    df_sample = df_peaks[df_peaks["Sample"].isin(sample_labels)]

                    from src.visualisation.mapping import build_peak_param_map_from_df

                    map_data, coord_type = build_peak_param_map_from_df(
                        df_sample, peak, tol, mode
                    )

                    if map_data is not None:
                        map_data = subset_map_data(
                            map_data, coord_type, use_map_subset, subset_first_n_points
                        )

                        fig = plot_map(
                            map_data,
                            title=f"{sample_name}: {peak} cm⁻¹ ({mode})",
                            label=mode,
                            plotmode=map_mode,
                            coord_type="Distance" if positional2D else coord_type,
                        )

                        if fig:
                            save_plot_func(
                                fig,
                                f"{sample_name}_{mode}_map_{peak}",
                                data=map_data_frame(map_data, coord_type, mode),
                            )

        # Intensity maps
        for sample_name, sample_labels in sample_groups.items():
            if df_raw is not None:
                print(f"\n Generating intensity map for: {sample_name}")

                df_subset = df_raw[df_raw["Sample"].isin(sample_labels)]

                from src.visualisation.mapping import build_intensity_map

                map_data, coord_type = build_intensity_map(df_subset)

                if map_data is not None:
                    map_data = subset_map_data(
                        map_data, coord_type, use_map_subset, subset_first_n_points
                    )

                    intensity_vmin = None
                    intensity_vmax = None
                    if use_manual_map_limits and manual_intensity_limits is not None:
                        intensity_vmin, intensity_vmax = manual_intensity_limits

                    fig = plot_map(
                        map_data,
                        title=f"{sample_name}: Integrated Intensity",
                        label="AUC",
                        plotmode=map_mode,
                        coord_type="Distance" if positional2D else coord_type,
                        vmin=intensity_vmin,
                        vmax=intensity_vmax,
                    )

                    if fig:
                        save_plot_func(
                            fig,
                            f"{sample_name}_intensity_map",
                            data=map_data_frame(map_data, coord_type, "AUC"),
                        )

    elif analysis_type == "positional_entexit":

        print("\n🗺️  Generating entrance/exit split maps...\n")

        # Font settings for large figures
        plt.rcParams.update(
            {"font.family": "sans-serif", "font.sans-serif": ["Arial"], "font.size": 25}
        )

        tol = peaks_config.get("tolerance", 2)
        threshold = peaks_config.get("intensity_threshold", 100)
        pairs = config.get("entexit_pairs", [])

        if not pairs:
            print("⚠️  No entexit_pairs found in config. Skipping entrance/exit maps.")
        else:
            split_cmap = config.get("plotting", {}).get("entexit_cmap", "viridis")
            diff_cmap = config.get("plotting", {}).get("entexit_diff_cmap", "RdBu_r")

            def base_name(sample_name):
                return re.split(r"_X|_R", sample_name)[0]

            def short_label(sample_name):
                for suffix in ("Ent", "Exit"):
                    if sample_name.endswith(f"_{suffix}"):
                        return suffix
                return sample_name

            def labels_for(name):
                return [s for s in df_peaks["Sample"].unique() if base_name(s) == name]

            for ent_name, exit_name in pairs:
                ent_labels = labels_for(ent_name)
                exit_labels = labels_for(exit_name)

                if not ent_labels or not exit_labels:
                    print(
                        f"⚠️  Pair [{ent_name}, {exit_name}] not found in data. Skipping."
                    )
                    continue

                print(f" Processing pair: {ent_name} / {exit_name}")
                ent_short = short_label(ent_name)
                exit_short = short_label(exit_name)

                # Generate split maps for each ratio
                for ratio_pair in ratios_config:
                    df_ent = df_peaks[df_peaks["Sample"].isin(ent_labels)]
                    df_exit = df_peaks[df_peaks["Sample"].isin(exit_labels)]

                    if df_raw is not None:
                        from src.visualisation.mapping import build_ratio_map_from_df

                        map_ent, coord_type = build_ratio_map_from_df(
                            df_ent,
                            ratio_pair,
                            tol,
                            df_spectrum=df_raw,
                            intensity_threshold=threshold,
                            intensity_by_sample=intensity_by_sample,
                        )
                        map_exit, _ = build_ratio_map_from_df(
                            df_exit,
                            ratio_pair,
                            tol,
                            df_spectrum=df_raw,
                            intensity_threshold=threshold,
                            intensity_by_sample=intensity_by_sample,
                        )
                    else:
                        map_ent = None
                        map_exit = None
                        coord_type = "XY"

                    if map_ent is not None and map_exit is not None:
                        ratio_vmin, ratio_vmax = get_ratio_map_limits(ratio_pair)
                        scale_ratio_map(map_ent, ratio_pair, ent_name)
                        scale_ratio_map(map_exit, ratio_pair, exit_name)

                        fig = plot_split_map(
                            map_ent,
                            map_exit,
                            title="",
                            label="Ratio",
                            lower_name=ent_short,
                            upper_name=exit_short,
                            cmap=split_cmap,
                            vmin=ratio_vmin,
                            vmax=ratio_vmax,
                        )

                        if fig:
                            plot_name = f"{ent_name}_vs_{exit_name}_{ratio_pair[0]}{ratio_pair[1]}"
                            save_plot_func(fig, f"split_ratio_map_{plot_name}")
                            plt.close(fig)

                        if use_cross_sections:
                            plot_name = f"{ent_name}_vs_{exit_name}_{ratio_pair[0]}{ratio_pair[1]}"
                            xsect_ylim = (
                                (ratio_vmin, ratio_vmax)
                                if ratio_vmin is not None and ratio_vmax is not None
                                else None
                            )
                            for y_value in cross_section_y:
                                fig_xsect = plot_cross_section_comparison(
                                    [
                                        (ent_short, map_ent, "tab:blue"),
                                        (exit_short, map_exit, "tab:orange"),
                                    ],
                                    y_value=y_value,
                                    label="Ratio",
                                    n_pixels=cross_section_pixels,
                                    ylim=xsect_ylim,
                                )
                                if fig_xsect:
                                    save_plot_func(
                                        fig_xsect,
                                        f"{plot_name}_xsect_y{y_value:g}",
                                        tight_bbox=False,
                                        data=pd.concat(
                                            [
                                                map_data_frame(
                                                    map_ent, coord_type, "Ratio"
                                                ).assign(Sample=ent_name),
                                                map_data_frame(
                                                    map_exit, coord_type, "Ratio"
                                                ).assign(Sample=exit_name),
                                            ]
                                        ),
                                    )
                                    plt.close(fig_xsect)

    print(f"\n{'='*60}")
    print("✅ STEP 2 COMPLETE")
    print(f"Output folder: {plots_folder}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(
            "Usage: python step2_plot_and_cross_sections.py <csv_folder> [plotting_config.yaml]"
        )
        print("\nExample:")
        print(
            "  python step2_plot_and_cross_sections.py csv_output/config-publication/20231215_143022"
        )
        print(
            "  python step2_plot_and_cross_sections.py csv_output/config-publication/20231215_143022 config/plotting-publication.yaml"
        )
        sys.exit(1)

    csv_folder = sys.argv[1]
    plotting_config = sys.argv[2] if len(sys.argv) > 2 else None

    run_step2(csv_folder, plotting_config)
