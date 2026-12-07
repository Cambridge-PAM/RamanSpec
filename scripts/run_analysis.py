from pathlib import Path
from datetime import datetime
import os
import subprocess
import re
import sys
import textwrap

# Add parent directory to path so src module can be imported
sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

from src.io.loader import load_files
from src.processing.pipeline import Pipeline
from src.processing.baseline import psalsa_baseline
from src.processing.normalise import auc_normalise
from src.processing.smoothing import smooth
from src.processing.crop import crop_map_edges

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

from src.fitting.peak_fitter import fit_peak_range
from src.analysis.ratios import compute_ratios


from src.visualisation.mapping import (
    build_ratio_map_from_df,
    build_peak_param_map_from_df,
    build_intensity_map,
    plot_map,
    plot_split_map,
    build_difference_map,
    extract_cross_section_at_y,
    plot_cross_section,
)

# -----------------------
# LOAD CONFIG
# -----------------------
with open("config/config-publication.yaml", encoding="utf-8") as f:
    config = yaml.safe_load(f)

# -----------------------
# INPUT SETTINGS
# -----------------------
input_config = config["input"]

base_path = input_config.get("base_path")
# An absolute "folder" overrides base_path; with no base_path, "folder" is relative to the repo
data_folder = (
    Path(base_path) / input_config["folder"] if base_path else input_config["folder"]
)
if not Path(data_folder).is_dir():
    raise FileNotFoundError(f"Data folder not found: {data_folder}")
indices = input_config.get("indices")
rename = input_config.get("rename")

# Several indices: analyse each file in turn as a separate run (child process per file)
_job = os.environ.get("RAMANSPEC_JOB")
_job_index = None
if _job is not None:
    _idx, _, _name = _job.partition("|")
    _job_index = _idx
    indices = [int(_idx)]
    rename = [_name] if _name else None
else:
    _all_files = sorted(f for f in os.listdir(data_folder) if f.endswith(".txt"))
    _idx_list = list(range(len(_all_files))) if indices is None else list(indices)
    if rename and len(rename) != len(_idx_list):
        raise ValueError(
            "input.rename must contain one name for each input.indices entry."
        )
    # positional_entexit pairs files, so all of them must be loaded in one run
    if len(_idx_list) > 1 and config["analysistype"] != "positional_entexit":
        for _k, _i in enumerate(_idx_list):
            _label = rename[_k] if rename else ""
            print(f"\n##### File {_k + 1}/{len(_idx_list)}: index {_i} {_label} #####")
            subprocess.run(
                [sys.executable, str(Path(__file__).resolve())],
                env={**os.environ, "RAMANSPEC_JOB": f"{_i}|{_label}"},
                cwd=os.getcwd(),
                check=True,
            )
        sys.exit(0)

input_config["indices"] = indices
input_config["rename"] = rename

experiment_name = Path(data_folder).name
analysis_type = config["analysistype"]
map_mode = config["plotting"].get("mappingmode", "pixel")
focus_range = config["plotting"].get("focus_range")
positional2D = config.get("positional2D", False)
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


map_subset_cfg = config.get("plotting", {}).get("map_subset", {})
use_map_subset = bool(map_subset_cfg.get("enabled", False))
subset_first_n_points = map_subset_cfg.get("first_n_points")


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


def select_nonpositional_points(spectrum_df, point_indices=None, point_names=None):
    if point_indices is None:
        return spectrum_df

    point_labels = list(spectrum_df["Sample"].drop_duplicates())
    selected_indices = list(point_indices)

    if any(index < 0 or index >= len(point_labels) for index in selected_indices):
        raise IndexError(
            f"nonpositional_indices must refer to points from 0 to {len(point_labels) - 1}."
        )

    selected_labels = [point_labels[index] for index in selected_indices]
    selected_df = spectrum_df[spectrum_df["Sample"].isin(selected_labels)].copy()

    if point_names is not None:
        point_names = list(point_names)
        if len(point_names) != len(selected_labels):
            raise ValueError(
                "nonpositional_rename must contain one name for each "
                "nonpositional_indices entry."
            )

        rename_map = dict(zip(selected_labels, point_names))
        selected_df["Sample"] = selected_df["Sample"].map(rename_map)

    return selected_df


# -----------------------
# LOAD DATA
# -----------------------
print(f"\n=== Loading data: {experiment_name} ===")

df = load_files(data_folder, indices, rename)

isPositional = any(col in df.columns for col in ["X_um", "Y_um", "R_um", "Z_um"])

crop_cfg = config.get("processing", {}).get("crop_edge_pixels", {})
if (
    isPositional
    and analysis_type in {"positional", "positional_entexit"}
    and crop_cfg.get("enabled", False)
):
    crop_pixels = crop_cfg.get("pixels", 1)
    print(f"✂️  Cropping {crop_pixels} outer pixel(s) from positional map edges...")
    df = crop_map_edges(df, crop_pixels)

if not isPositional and analysis_type == "positional":
    print(
        "⚠️  Warning: Data does not contain positional information but analysis type is set to 'positional'. Proceeding with non-positional analysis."
    )
    analysis_type = "non-positional"

if analysis_type == "non-positional" and isPositional:
    df = select_nonpositional_points(
        df, config.get("nonpositional_indices"), config.get("nonpositional_rename")
    )
    print(f"Selected {df['Sample'].nunique()} non-positional points.")

# Label from the config renames (as applied), used on figures and in filenames
_names = list(rename or [])
rename_label = "_".join(re.sub(r'[<>:"/\\|?*\s]+', "-", str(n)) for n in _names)
if rename_label:
    file_prefix = f"{experiment_name}_{rename_label}"
elif _job_index is not None:
    file_prefix = f"{experiment_name}_file_{_job_index}"
else:
    file_prefix = experiment_name

_save_plot = save_plot

# positional_entexit filenames carry the pair name instead of every renamed file
_pair_mode = analysis_type == "positional_entexit"
if _pair_mode:
    file_prefix = experiment_name


def save_plot(fig, experiment_name, plot_type, **kwargs):
    if rename_label and not _pair_mode:
        fig.text(
            0.01,
            0.995,
            ", ".join(map(str, _names)),
            ha="left",
            va="bottom",
            fontsize=8,
            color="gray",
        )
    return _save_plot(
        fig, experiment_name, plot_type, file_prefix=file_prefix, **kwargs
    )


# -----------------------
# HANDLE LINE SCAN (positional2D)
# -----------------------
if positional2D and isPositional:
    print("⚙️  Treating positional data as a line scan (2D)...")
    # Calculate cumulative distance for line scan
    if "X_um" in df.columns and "Y_um" in df.columns:
        df["Distance"] = np.sqrt(
            (df["X_um"] - df["X_um"].iloc[0]) ** 2
            + (df["Y_um"] - df["Y_um"].iloc[0]) ** 2
        )
    elif "R_um" in df.columns and "Z_um" in df.columns:
        df["Distance"] = np.sqrt(
            (df["R_um"] - df["R_um"].iloc[0]) ** 2
            + (df["Z_um"] - df["Z_um"].iloc[0]) ** 2
        )
    else:
        raise ValueError(
            "Positional2D requires X/Y or R/Z coordinates to calculate distance."
        )
    # Replace positional columns with Distance for plotting
    df = df.drop(columns=["X_um", "Y_um", "R_um", "Z_um"], errors="ignore")

# -----------------------
# PROCESSING PIPELINE
# -----------------------
print("Applying processing pipeline...")

pipe = Pipeline()

processing = config.get("processing", {})

if processing.get("baseline", False):
    print(" - Baseline correction")
    pipe.add(psalsa_baseline)

if processing.get("normalize", False):
    print(" - Normalisation")
    pipe.add(auc_normalise)

if processing.get("smoothing", False):
    print(" - Smoothing")
    pipe.add(smooth)

df_proc = pipe.run(df)

# -----------------------
# PEAK FITTING
# -----------------------
print("Fitting peaks...")

all_results = []
all_fit_outputs = []

for range_name, r in config["peaks"]["ranges"].items():

    print(f"--- Fitting {range_name} ({r['bounds']}) ---")

    results, fit_outputs = fit_peak_range(
        df_proc, r["bounds"], r["peaks"], config["peaks"]["tolerance"]
    )

    all_results.extend(results)
    all_fit_outputs.extend(fit_outputs)

    # ✅ LOOP OVER EVERY SAMPLE FIT
    if analysis_type == "non-positional":
        for fit in fit_outputs:

            sample = fit["Sample"]

            fig = plot_peak_fit(
                df_proc, fit["params"], fit["peaks"], fit["bounds"], sample
            )

            if fig is None:
                print("none")
                continue

            # ✅ UNIQUE NAME PER FIT
            plot_name = f"{range_name}__{sample}"

            save_plot(
                fig,
                experiment_name,
                f"fit_{plot_name}",
                data=peak_fit_data(
                    df_proc, fit["params"], fit["peaks"], fit["bounds"], sample
                ),
            )

# -----------------------
# RATIOS
# -----------------------
df_peaks = pd.DataFrame(all_results)
print("\nComputing ratios...")

df_ratios = compute_ratios(
    df_peaks,
    config["ratios"],
    df_spectrum=df,  # Pass the full spectrum DataFrame
    intensity_threshold=config["peaks"].get(
        "intensity_threshold", 100
    ),  # Default threshold is 100
)
df_ratios["Ratio"] = df_ratios.apply(
    lambda row: row["Ratio"]
    * get_ratio_multiplier((row["Peak1"], row["Peak2"]), row["Sample"]),
    axis=1,
)

# print("\n=== RATIOS ===")
# print(df_ratios)


if analysis_type == "non-positional":
    # -----------------------
    # RAW PLOT
    # -----------------------
    print("Plotting raw data...")
    fig_raw, style_map = plot(
        df,
        focus_range=focus_range,
    )
    plt.title("Raw Spectra")

    save_plot(
        fig_raw,
        experiment_name,
        "raw_spectra",
        data=spectra_data(df, focus_range=focus_range),
    )

    # -----------------------
    # PROCESSED PLOT
    # -----------------------
    print("Plotting processed data...")

    offset_step = None
    if config["plotting"]["offset"].get("enabled", False):
        offset_step = config["plotting"]["offset"].get("step", None)

    fig_proc, style_map = plot(
        df_proc,
        style_map=style_map,
        offset_step=offset_step,
        focus_range=focus_range,
        detect_peaks=True,
    )
    # plt.title("Processed Spectra")
    # plt.show()

    save_plot(
        fig_proc,
        experiment_name,
        "processed_spectra",
        data=spectra_data(df_proc, offset_step, focus_range),
    )

    # -----------------------
    # COMPARE KEY PEAKS
    # -----------------------

    print("Plotting fitted peak comparisons...")

    fig_compare, style_map = plot_peak_ratio_comparison(
        all_fit_outputs,
        config["ratios"],
        config["peaks"]["tolerance"],
        style_map=style_map,
    )

    save_plot(
        fig_compare,
        experiment_name,
        "peak_ratio_comparison",
        data=peak_comparison_data(
            all_fit_outputs, config["ratios"], config["peaks"]["tolerance"]
        ),
    )

    # -----------------------
    # PEAK INTENSITY PLOT
    # -----------------------
    print("Plotting peak intensities...")
    print(df_peaks)

    fig_peak = plot_all_peaks(df_peaks)
    # plt.title("Peak Intensities")
    # plt.show()

    save_plot(fig_peak, experiment_name, "peak_area", data=df_peaks)

    # -----------------------
    # RATIO PLOTS
    # -----------------------
    print("Plotting ratios")
    fig_ratio, style_map = plot_ratios(df_ratios, style_map=style_map)
    # plt.title("Peak Ratios")
    # plt.show()

    save_plot(fig_ratio, experiment_name, "ratios", data=df_ratios)

elif analysis_type == "positional":

    print("\n=== Generating positional maps ===")

    tol = config["peaks"]["tolerance"]

    # -----------------------
    # GROUP BY BASE SAMPLE
    # -----------------------
    sample_groups = {}

    for sample_name in df["Sample"].unique():

        # Base sample = everything before coordinate suffix
        if "_X" in sample_name:
            base = sample_name.split("_X")[0]
        elif "_R" in sample_name:
            base = sample_name.split("_R")[0]
        else:
            base = sample_name

        if base not in sample_groups:
            sample_groups[base] = []

        sample_groups[base].append(sample_name)

    # -----------------------
    # LOOP: sample → maps
    # -----------------------
    for sample_name, sample_labels in sample_groups.items():

        print(f"\n ==> Processing sample: {sample_name}")

        print(f" => Generating peak ratio maps for {sample_name}...")
        # -----------------------
        # RATIO MAPS
        # -----------------------
        for ratio_pair in config["ratios"]:

            df_sample = df_peaks[df_peaks["Sample"].isin(sample_labels)]

            map_data, coord_type = build_ratio_map_from_df(
                df_sample,
                ratio_pair,
                tol,
                df_spectrum=df,  # Pass the full spectrum DataFrame
                intensity_threshold=config["peaks"].get(
                    "intensity_threshold", 100
                ),  # Default threshold is 100
            )
            scale_ratio_map(map_data, ratio_pair, sample_name)
            map_data = subset_map_data(
                map_data, coord_type, use_map_subset, subset_first_n_points
            )

            print(f" [-] {sample_name}, {ratio_pair} → map points:", len(map_data))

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
                save_plot(
                    fig,
                    experiment_name,
                    f"{sample_name}_ratio_map_{ratio_pair[0]}_{ratio_pair[1]}",
                    data=map_data_frame(
                        map_data,
                        coord_type,
                        "Ratio",
                    ),
                )

        # -----------------------
        # PEAK PARAMETER MAPS
        # -----------------------
        print(f" => Generating peak parameter maps for {sample_name}...")

        target_peaks = sorted(set([p for pair in config["ratios"] for p in pair]))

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

                map_data, coord_type = build_peak_param_map_from_df(
                    df_sample, peak, tol, mode
                )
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
                    save_plot(
                        fig,
                        experiment_name,
                        f"{sample_name}_{mode}_map_{peak}",
                        data=map_data_frame(
                            map_data,
                            coord_type,
                            mode,
                        ),
                    )

        # -----------------------
        # RAW INTENSITY MAP
        # -----------------------
        print(f" => Generating raw intensity map for {sample_name}...")

        # ✅ filter df for this sample only
        df_subset = df[df["Sample"].isin(sample_labels)]

        map_data, coord_type = build_intensity_map(df_subset)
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
            save_plot(
                fig,
                experiment_name,
                f"{sample_name}_intensity_map",
                data=map_data_frame(
                    map_data, "Distance" if positional2D else coord_type, "AUC"
                ),
            )

elif analysis_type == "positional_entexit":

    print("\n=== Generating entrance/exit split maps ===")

    # Double the default 10 pt text, in Arial (embedded as editable text in PDFs)
    plt.rcParams.update(
        {"font.family": "sans-serif", "font.sans-serif": ["Arial"], "font.size": 25}
    )

    if not isPositional or positional2D:
        raise ValueError("positional_entexit requires 2D positional (XY or RZ) data.")

    pairs = config.get("entexit_pairs")
    if not pairs:
        raise ValueError(
            "positional_entexit requires 'entexit_pairs' in the config, "
            "e.g. [[TEP_Ent, TEP_Exit], [MEP_Ent, MEP_Exit]]."
        )

    tol = config["peaks"]["tolerance"]
    threshold = config["peaks"].get("intensity_threshold", 100)
    split_cmap = config.get("plotting", {}).get("entexit_cmap", "viridis")
    diff_cmap = config.get("plotting", {}).get("entexit_diff_cmap", "RdBu_r")
    target_peaks = sorted(set([p for pair in config["ratios"] for p in pair]))

    def base_name(sample_name):
        return re.split(r"_X|_R", sample_name)[0]

    def labels_for(name):
        return [s for s in df["Sample"].unique() if base_name(s) == name]

    for ent_name, exit_name in pairs:
        ent_labels = labels_for(ent_name)
        exit_labels = labels_for(exit_name)
        if not ent_labels or not exit_labels:
            raise ValueError(
                f"Pair [{ent_name}, {exit_name}] not found in loaded samples "
                f"{sorted({base_name(s) for s in df['Sample'].unique()})}."
            )
        pair_name = f"{ent_name}_vs_{exit_name}"
        print(f"\n ==> Processing pair: {ent_name} / {exit_name}")

        def peaks_of(labels):
            return df_peaks[df_peaks["Sample"].isin(labels)]

        def extract_label_suffix(name):
            """Extract 'Ent' or 'Exit' from names like 'TEP_Ent' or 'TEP_Exit'."""
            if name.endswith("_Ent"):
                return "Ent"
            elif name.endswith("_Exit"):
                return "Exit"
            else:
                return name

        ent_label_short = extract_label_suffix(ent_name)
        exit_label_short = extract_label_suffix(exit_name)

        def emit(
            map_ent, map_exit, title, label, plot_type, vmin=None, vmax=None, pdf=False
        ):
            # Fixed-size figures at a large font need wrapped titles to avoid clipping
            title = textwrap.fill(title, 30)
            fig = plot_split_map(
                map_ent,
                map_exit,
                title=title,
                label=label,
                lower_name=ent_label_short,
                upper_name=exit_label_short,
                cmap=split_cmap,
                vmin=vmin,
                vmax=vmax,
            )
            if fig:
                save_plot(
                    fig,
                    experiment_name,
                    f"{pair_name}__{plot_type}",
                    pdf=pdf,
                    data=pd.concat(
                        [
                            map_data_frame(map_ent, coord, label).assign(
                                Sample=ent_name
                            ),
                            map_data_frame(map_exit, coord, label).assign(
                                Sample=exit_name
                            ),
                        ]
                    ),
                )

            # Cross-section at Y=10
            fig_xsect_ent = plot_cross_section(
                map_ent,
                y_value=10,
                title=f"{title.replace(chr(10), ' ')} - {ent_label_short} (Y=10)",
                label=label,
                vmin=vmin,
                vmax=vmax,
            )
            if fig_xsect_ent:
                save_plot(
                    fig_xsect_ent,
                    experiment_name,
                    f"{pair_name}__{plot_type}_xsect_y10_{ent_label_short.lower()}",
                    pdf=pdf,
                    data=map_data_frame(map_ent, coord, label),
                )

            fig_xsect_exit = plot_cross_section(
                map_exit,
                y_value=10,
                title=f"{title.replace(chr(10), ' ')} - {exit_label_short} (Y=10)",
                label=label,
                vmin=vmin,
                vmax=vmax,
            )
            if fig_xsect_exit:
                save_plot(
                    fig_xsect_exit,
                    experiment_name,
                    f"{pair_name}__{plot_type}_xsect_y10_{exit_label_short.lower()}",
                    pdf=pdf,
                    data=map_data_frame(map_exit, coord, label),
                )

            # Separate Exit - Ent difference map on a symmetric diverging scale
            diff = build_difference_map(map_exit, map_ent)
            if len(diff) == 0:
                return
            finite = diff[np.isfinite(diff[:, -1]), -1]
            if len(finite) == 0:
                return
            lim = float(np.max(np.abs(finite)))
            fig_diff = plot_map(
                diff,
                title=f"{title}\nDifference ({exit_label_short} − {ent_label_short})",
                label=f"{label} ({exit_label_short} − {ent_label_short})",
                cmap=diff_cmap,
                plotmode="pixel",
                coord_type=coord,
                vmin=-lim,
                vmax=lim,
            )
            if fig_diff:
                save_plot(
                    fig_diff,
                    experiment_name,
                    f"{pair_name}__{plot_type}_difference",
                    pdf=pdf,
                    data=map_data_frame(diff, coord, f"{label}_diff"),
                )

        # Ratio maps
        for ratio_pair in config["ratios"]:
            ratio_vmin, ratio_vmax = get_ratio_map_limits(ratio_pair)
            maps = []
            for labels in (ent_labels, exit_labels):
                m, coord = build_ratio_map_from_df(
                    peaks_of(labels),
                    ratio_pair,
                    tol,
                    df_spectrum=df,
                    intensity_threshold=threshold,
                )
                scale_ratio_map(m, ratio_pair, labels[0])
                maps.append(m)
            emit(
                *maps,
                title=f"{ent_name} / {exit_name}: {ratio_pair[0]} / {ratio_pair[1]} Peak Ratio",
                label="Ratio",
                plot_type=f"ratio_{ratio_pair[0]}_over_{ratio_pair[1]}",
                pdf=True,
                vmin=ratio_vmin,
                vmax=ratio_vmax,
            )

        # Peak area maps
        for peak in target_peaks:
            maps = []
            for labels in (ent_labels, exit_labels):
                m, coord = build_peak_param_map_from_df(
                    peaks_of(labels), peak, tol, "PeakArea"
                )
                maps.append(m)
            emit(
                *maps,
                title=f"{ent_name} / {exit_name}: {peak} cm⁻¹ (PeakArea)",
                label="PeakArea",
                plot_type=f"PeakArea_{peak}",
            )

# -----------------------
# SAVE DATA
# -----------------------
output_folder = Path("outputs") / experiment_name
output_folder.mkdir(parents=True, exist_ok=True)


def _git(*args):
    try:
        return subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parent.parent,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


git_commit = _git("rev-parse", "HEAD") or "unknown"
git_branch = _git("rev-parse", "--abbrev-ref", "HEAD") or "unknown"
git_dirty = _git("status", "--porcelain")
if git_dirty is None:
    dirty_note = "unknown"
else:
    dirty_note = "yes (uncommitted changes)" if git_dirty else "no"

with open(output_folder / f"{file_prefix}_metadata.txt", "w", encoding="utf-8") as f:
    f.write("RamanSpec analysis metadata\n")
    f.write("===========================\n")
    f.write(f"Run time: {datetime.now().isoformat(timespec='seconds')}\n")
    f.write(f"Experiment: {experiment_name}\n")
    f.write(f"Git commit: {git_commit}\n")
    f.write(f"Git branch: {git_branch}\n")
    f.write(f"Uncommitted changes: {dirty_note}\n")
    f.write("\nconfig.yaml parameters\n")
    f.write("----------------------\n")
    yaml.safe_dump(config, f, sort_keys=False, default_flow_style=False)

# df_proc.to_csv(output_folder / f"{experiment_name}_processed.csv", index=False)
# df_peaks.to_csv(output_folder / f"{experiment_name}_peaks.csv", index=False)
# df_ratios.to_csv(output_folder / f"{experiment_name}_ratios.csv", index=False)

print(f"\n✅ All outputs saved to: {output_folder}")
