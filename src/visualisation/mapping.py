import numpy as np
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator, MultipleLocator
from scipy.interpolate import griddata
from src.fitting.voigt import voigt


# -------------------------------------------------
# UTILITY: Extract coordinates (XY or RZ)
# -------------------------------------------------
def parse_coordinates(sample_name):
    """
    Supports:
    - XY → _X..._Y...
    - RZ → _R..._Z...
    Returns: (x, y, coord_type)
    """

    try:
        if "_X" in sample_name and "_Y" in sample_name:
            x = float(sample_name.split("_X")[1].split("_")[0])
            y = float(sample_name.split("_Y")[1])
            return x, y, "XY"

        elif "_R" in sample_name and "_Z" in sample_name:
            r = float(sample_name.split("_R")[1].split("_")[0])
            z = float(sample_name.split("_Z")[1])
            return r, z, "RZ"

    except:
        pass

    return None, None, None


def get_base_sample_name(name):
    if "_X" in name:
        return name.split("_X")[0]
    elif "_R" in name:
        return name.split("_R")[0]
    return name


def integrated_intensity_by_sample(df_spectrum):
    """Calculate the integrated raw intensity once for each sample."""
    intensity_by_sample = {}
    for sample, spectrum_grp in df_spectrum.groupby("Sample", sort=False):
        spectrum_x = spectrum_grp["RamanShift"].to_numpy()
        spectrum_y = spectrum_grp["Intensity"].to_numpy()
        order = np.argsort(spectrum_x)
        intensity_by_sample[sample] = np.trapz(spectrum_y[order], spectrum_x[order])
    return intensity_by_sample


# -------------------------------------------------
# Map Builders
# -------------------------------------------------
def build_peak_param_map_from_df(df_peaks, peak, tolerance, mode):
    """
    Build a peak parameter map from the DataFrame of peaks.
    Handles both 2D positional data (X, Y or R, Z) and 1D distance data.
    """
    records = []

    for sample, grp in df_peaks.groupby("Sample"):
        if "Distance" in grp.columns:
            x = grp["Distance"].iloc[0]
            y = None  # No y-coordinate for Distance
            coord_type = "Distance"
        else:
            x, y, coord_type = parse_coordinates(sample)
            if x is None:
                continue

        grp = grp.copy()
        grp["diff"] = abs(grp["Peak"] - peak)

        closest = grp.loc[grp["diff"].idxmin()]

        if closest["diff"] > tolerance:
            val = np.nan
        else:
            val = closest.get(mode, np.nan)

        records.append([x, y, val] if coord_type != "Distance" else [x, val])

    return np.array(records), coord_type


def build_ratio_map_from_df(
    df_peaks,
    ratio_pair,
    tolerance,
    df_spectrum,
    intensity_threshold=100,
    intensity_by_sample=None,
):
    """
    Build a ratio map from the DataFrame of peaks, ensuring the total spectral integrated intensity is above a threshold.

    Parameters:
        df_peaks (pd.DataFrame): DataFrame containing peak information.
        ratio_pair (tuple): Pair of peaks for ratio calculation.
        tolerance (float): Tolerance for peak matching.
        df_spectrum (pd.DataFrame): DataFrame containing the full spectrum for each pixel.
        intensity_threshold (float): Minimum total spectral integrated intensity required to calculate the ratio.

    Returns:
        np.array: Array of ratio map data.
        str: Coordinate type (e.g., "Distance", "XY").
    """
    p1, p2 = ratio_pair
    records = []
    if intensity_by_sample is None:
        intensity_by_sample = integrated_intensity_by_sample(df_spectrum)

    for sample, grp in df_peaks.groupby("Sample"):
        # Extract positional coordinates
        if "Distance" in grp.columns:
            x_pos = grp["Distance"].iloc[0]
            y_pos = None
            coord_type = "Distance"
        else:
            x_pos, y_pos, coord_type = parse_coordinates(sample)
            if x_pos is None:
                continue

        total_intensity = intensity_by_sample.get(sample)
        if total_intensity is None:
            continue

        # Skip if total intensity is below the threshold
        if total_intensity < intensity_threshold:
            records.append(
                [x_pos, y_pos, 0] if coord_type != "Distance" else [x_pos, 0]
            )
            continue

        # Match peaks and calculate ratio
        grp = grp.copy()
        grp["diff1"] = abs(grp["Peak"] - p1)
        grp["diff2"] = abs(grp["Peak"] - p2)
        peak1 = grp.loc[grp["diff1"].idxmin()]
        peak2 = grp.loc[grp["diff2"].idxmin()]

        if peak1["diff1"] > tolerance or peak2["diff2"] > tolerance:
            val = 0.0
        elif (
            not np.isfinite(peak1["PeakArea"])
            or not np.isfinite(peak2["PeakArea"])
            or peak2["PeakArea"] == 0
        ):
            val = 0.0
        else:
            val = peak1["PeakArea"] / peak2["PeakArea"]
            if not np.isfinite(val) or abs(val) > 100:
                val = 0.0
            else:
                val = float(np.nan_to_num(val, nan=0.0, posinf=0.0, neginf=0.0))

        records.append(
            [x_pos, y_pos, val] if coord_type != "Distance" else [x_pos, val]
        )

    if len(records) == 0:
        return np.array([]), coord_type

    return np.array(records), coord_type


# -------------------------------------------------
# PLOT SCATTER MAP (BASE)
# -------------------------------------------------


def plot_map(
    map_data,
    title,
    label="Value",
    cmap="viridis",
    plotmode="pixel",
    coord_type="XY",
    vmin=None,
    vmax=None,
    depth_direction="positive",
    x_pixel_coordinates=None,
):
    if map_data is None or len(map_data) == 0:
        print(title, " : ⚠️ No positional data available")
        return None

    x = map_data[:, 0]
    z = map_data[:, -1]  # Intensity or value to plot

    # Handle 2D positional data
    y = map_data[:, 1] if coord_type != "Distance" else None

    # -----------------------
    # REMOVE NaNs
    # -----------------------
    valid = ~np.isnan(z)
    x, z = x[valid], z[valid]
    if y is not None:
        y = y[valid]
    if len(z) == 0:
        print(title, " : ⚠️ No valid values to plot")
        return None

    # -----------------------
    # SORT BY DISTANCE (if applicable)
    # -----------------------
    if coord_type == "Distance":
        sorted_indices = np.argsort(x)
        x = x[sorted_indices]
        z = z[sorted_indices]

    if vmin == None:
        vmin = np.nanmin(z)
    if vmax == None:
        vmax = np.nanmax(z)

    fig = plt.figure(figsize=(8, 6))

    # =====================================================
    # ✅ MODE 0: 2D LINE PLOT (Distance)
    # =====================================================
    if coord_type == "Distance":
        ax = fig.add_subplot(111)
        scatter = ax.scatter(x, z, c=z, cmap=cmap, vmin=vmin, vmax=vmax)
        plt.colorbar(scatter, ax=ax, label=label)
        ax.set_xlabel("Distance (µm)")
        ax.set_ylabel(label)

    # =====================================================
    # ✅ MODE: DEPTH PLOT
    # =====================================================
    elif plotmode == "depth":
        if coord_type != "RZ":
            raise ValueError("Depth plots require RZ coordinate data.")

        ax = fig.add_subplot(111)

        # Adjust depth direction
        if depth_direction == "negative":
            y = -y

        # Create scatter plot
        scatter = ax.scatter(z, y, c=x, cmap=cmap, s=100, edgecolors="k", linewidth=0.4)

        ax.set_xlabel(label)
        ax.set_ylabel("Depth (Z µm)")
        ax.set_title(title)
        ax.set_xlim([vmin, vmax])

        # Add legend for unique R-coordinates
        unique_r = np.unique(x)
        for r in unique_r:
            mask = x == r
            ax.scatter(z[mask], y[mask], label=f"R = {r:.2f} µm", s=100, edgecolors="k")

    # =====================================================
    # ✅ MODE 1: PIXEL GRID (default, best for Raman maps)
    # =====================================================
    elif plotmode == "pixel":
        ax = fig.add_subplot(111)
        x_unique = (
            np.asarray(x_pixel_coordinates)
            if x_pixel_coordinates is not None
            else np.sort(np.unique(x))
        )
        y_unique = np.sort(np.unique(y))
        nx = len(x_unique)
        ny = len(y_unique)
        Z = np.full((ny, nx), np.nan)
        for xi, yi, zi in zip(x, y, z):
            ix = np.where(x_unique == xi)[0][0]
            iy = np.where(y_unique == yi)[0][0]
            Z[iy, ix] = zi
        if x_pixel_coordinates is None:
            im = ax.imshow(
                Z,
                extent=(x_unique.min(), x_unique.max(), y_unique.min(), y_unique.max()),
                origin="lower",
                cmap=cmap,
                aspect="equal",
                vmin=vmin,
                vmax=vmax,
            )
        else:
            im = ax.pcolormesh(
                _pixel_edges(x_unique),
                _pixel_edges(y_unique),
                Z,
                cmap=cmap,
                vmin=vmin,
                vmax=vmax,
            )
            ax.set_aspect("equal")
        plt.colorbar(im, ax=ax, label=label)

    # =====================================================
    # ✅ MODE 2: SCATTER ONLY
    # =====================================================
    elif plotmode == "scatter":
        ax = fig.add_subplot(111)
        sc = ax.scatter(
            x,
            y,
            c=z,
            cmap=cmap,
            s=80,
            edgecolors="k",
            linewidth=0.4,
            vmin=vmin,
            vmax=vmax,
        )
        plt.colorbar(sc, ax=ax, label=label)

    # =====================================================
    # ✅ MODE 3: INTERPOLATED HEATMAP
    # =====================================================
    elif plotmode == "interp":
        if len(x) < 4:
            print("⚠️ Not enough points for interpolation")
            return None
        ax = fig.add_subplot(111)
        xi = np.linspace(min(x), max(x), 150)
        yi = np.linspace(min(y), max(y), 150)
        XI, YI = np.meshgrid(xi, yi)
        ZI = griddata((x, y), z, (XI, YI), method="cubic")
        im = ax.imshow(
            ZI,
            extent=(min(x), max(x), min(y), max(y)),
            origin="lower",
            cmap=cmap,
            aspect="auto",
            vmin=vmin,
            vmax=vmax,
        )
        plt.colorbar(im, ax=ax, label=label)

    # =====================================================
    # ✅ MODE 4: 3D PLOT
    # =====================================================
    elif plotmode == "3d":
        ax = fig.add_subplot(111, projection="3d")
        sc = ax.scatter(
            x,
            y,
            z,
            c=z,
            cmap=cmap,
            s=50,
            edgecolors="k",
            linewidth=0.4,
            vmin=vmin,
            vmax=vmax,
        )
        ax.set_xlabel("X (µm)" if coord_type == "XY" else "R (µm)")
        ax.set_ylabel("Y (µm)" if coord_type == "XY" else "Z (µm)")
        ax.set_zlabel(label)
        fig.colorbar(sc, ax=ax, label=label)

    # =====================================================
    # ✅ MODE 5: SLICE PLOT
    # =====================================================
    elif plotmode == "slice":
        ax = fig.add_subplot(111)
        if coord_type == "XY":
            ax.plot(x, z, "o-", label="Y-Axis Slice")
            ax.set_xlabel("X (µm)")
            ax.set_ylabel(label)
        elif coord_type == "RZ":
            ax.plot(y, z, "o-", label="Z-Axis Slice")
            ax.set_xlabel("R (µm)")
            ax.set_ylabel(label)
        ax.legend()

    else:
        raise ValueError(f"Unknown plotting mode: {plotmode}")

    # -----------------------
    # AXES
    # -----------------------
    if plotmode != "3d":
        if coord_type != "Distance":
            if coord_type == "XY":
                ax.set_xlabel("X (µm)")
                ax.set_ylabel("Y (µm)")
                ax.invert_yaxis()
            elif coord_type == "RZ":
                if plotmode != "depth":
                    ax.set_xlabel("R (µm)")
                    ax.set_ylabel("Z (µm)")
                    ax.invert_yaxis()

    if plotmode == "pixel" and coord_type in {"XY", "RZ"}:
        _set_map_tick_spacing(ax)

    ax.set_title(title)
    plt.tight_layout()
    return fig


# -------------------------------------------------
# SPLIT (ENTRANCE / EXIT) MAP
# -------------------------------------------------
def _set_map_tick_spacing(ax):
    span = max(abs(np.diff(ax.get_xlim())[0]), abs(np.diff(ax.get_ylim())[0]))
    ticks = MaxNLocator(nbins=5).tick_values(0, span)
    step = ticks[1] - ticks[0]
    ax.xaxis.set_major_locator(MultipleLocator(step))
    ax.yaxis.set_major_locator(MultipleLocator(step))


def _pixel_edges(coordinates):
    """Return pixel boundaries from sorted pixel-center coordinates."""
    coordinates = np.asarray(coordinates)
    if len(coordinates) == 1:
        return np.array([coordinates[0] - 0.5, coordinates[0] + 0.5])
    midpoints = (coordinates[:-1] + coordinates[1:]) / 2
    return np.concatenate(
        (
            [coordinates[0] - (midpoints[0] - coordinates[0])],
            midpoints,
            [coordinates[-1] + (coordinates[-1] - midpoints[-1])],
        )
    )


def _map_to_grid(map_data):
    """Convert [x, y, value] records to a (ny, nx) grid, row 0 = lowest y."""
    x, y, z = map_data[:, 0], map_data[:, 1], map_data[:, -1]
    x_unique = np.sort(np.unique(x))
    y_unique = np.sort(np.unique(y))
    grid = np.full((len(y_unique), len(x_unique)), np.nan)
    ix = np.searchsorted(x_unique, x)
    iy = np.searchsorted(y_unique, y)
    grid[iy, ix] = z
    return grid


def build_difference_map(map_minuend, map_subtrahend):
    """Return [x, y, minuend - subtrahend] for pixels present in both 2D maps."""
    for m in (map_minuend, map_subtrahend):
        if m is None or len(m) == 0 or m.ndim != 2 or m.shape[1] < 3:
            return np.array([])
    sub = {(x, y): v for x, y, v in map_subtrahend[:, :3]}
    records = [
        [x, y, v - sub[(x, y)]] for x, y, v in map_minuend[:, :3] if (x, y) in sub
    ]
    return np.array(records)


def plot_split_map(
    map_lower,
    map_upper,
    title,
    label="Value",
    lower_name="Entrance",
    upper_name="Exit",
    cmap="viridis",
    vmin=None,
    vmax=None,
):
    """
    Square map split along the diagonal: the bottom-left triangle shows
    map_lower and the top-right triangle shows map_upper. Both use the same
    colour map and colour scale. Maps must be 2D (XY or RZ) with matching grids.
    """
    for m in (map_lower, map_upper):
        if m is None or len(m) == 0 or m.ndim != 2 or m.shape[1] < 3:
            print(title, " : ⚠️ No 2D positional data available for split map")
            return None

    grid_lower = _map_to_grid(map_lower)
    grid_upper = _map_to_grid(map_upper)
    if grid_lower.shape != grid_upper.shape:
        print(
            title,
            f" : ⚠️ Grid sizes differ ({grid_lower.shape} vs {grid_upper.shape}); skipping",
        )
        return None

    x_lower = np.unique(map_lower[:, 0])
    x_upper = np.unique(map_upper[:, 0])
    if not np.array_equal(x_lower, x_upper):
        print(title, " : ⚠️ X coordinates differ; skipping split map")
        return None

    y_lower = np.unique(map_lower[:, 1])
    y_upper = np.unique(map_upper[:, 1])
    if not np.array_equal(y_lower, y_upper):
        print(title, " : ⚠️ Y coordinates differ; skipping split map")
        return None

    ny, nx = grid_lower.shape
    rows = np.arange(ny)[:, None] / max(ny - 1, 1)
    cols = np.arange(nx)[None, :] / max(nx - 1, 1)
    # Row 0 is drawn at the top, so rows below the diagonal have rows >= cols
    lower_mask = rows >= cols
    combined = np.where(lower_mask, grid_lower, grid_upper)

    values = combined[np.isfinite(combined)]
    if len(values) == 0:
        print(title, " : ⚠️ No valid values to plot")
        return None
    if vmin is None:
        vmin = values.min()
    if vmax is None:
        vmax = values.max()

    fig = plt.figure(figsize=(8, 6))
    ax = fig.add_subplot(111)
    x_edges = _pixel_edges(x_lower)
    y_edges = _pixel_edges(y_lower)
    im = ax.pcolormesh(
        x_edges,
        y_edges,
        combined,
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
    )
    ax.invert_yaxis()
    ax.set_box_aspect(ny / nx)
    plt.colorbar(im, ax=ax, label=label)
    # White gap along the top-left to bottom-right diagonal separating the triangles
    ax.plot(
        [x_edges[0], x_edges[-1]],
        [y_edges[0], y_edges[-1]],
        color="white",
        linewidth=20,
        solid_capstyle="butt",
    )
    label_style = dict(
        fontsize=plt.rcParams["font.size"] * 1.1,
        fontweight="bold",
        color="k",
        bbox=dict(facecolor="w", edgecolor="k", alpha=0.85, boxstyle="round,pad=0.3"),
    )
    # Labels sit in the right-angle corner of each triangle, away from the divider
    ax.text(
        0.04,
        0.05,
        lower_name,
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        **label_style,
    )
    ax.text(
        0.96,
        0.95,
        upper_name,
        transform=ax.transAxes,
        ha="right",
        va="top",
        **label_style,
    )
    ax.set_xlabel("X / R (µm)")
    ax.set_ylabel("Y / Z (µm)")
    ax.set_title(title)
    _set_map_tick_spacing(ax)
    plt.tight_layout()
    return fig


# -------------------------------------------------
# PEAK RATIO MAP
# -------------------------------------------------
def build_ratio_map(fit_outputs, ratio_pair, tolerance, intensity_threshold=100):
    """
    Build a ratio map from the fitted outputs, ensuring the total spectral integrated intensity is above a threshold.

    Parameters:
        fit_outputs (list): List of fitted outputs containing peak parameters.
        ratio_pair (tuple): Pair of peaks for ratio calculation.
        tolerance (float): Tolerance for peak matching.
        intensity_threshold (float): Minimum total spectral integrated intensity required to calculate the ratio.

    Returns:
        np.array: Array of ratio map data.
        str: Coordinate type (e.g., "Distance", "XY").
    """
    p1, p2 = ratio_pair
    records = []

    for fit in fit_outputs:
        sample = fit["Sample"]

        # Extract positional coordinates
        x_pos, y_pos, coord_type = parse_coordinates(sample)
        if x_pos is None:
            continue

        params = fit["params"]
        peaks = fit["peaks"]

        # Calculate total spectral integrated intensity
        total_intensity = np.trapz(fit["Intensity"], fit["RamanShift"])

        # Skip if total intensity is below the threshold
        if total_intensity < intensity_threshold:
            records.append([x_pos, y_pos, np.nan])
            continue

        # Get peak areas
        def get_peakarea(target):
            idx = np.argmin([abs(p - target) for p in peaks])
            a, c, s, g = params[idx * 4 : (idx + 1) * 4]
            x_local = np.linspace(c - 10, c + 10, 200)
            y_local = voigt(x_local, a, c, s, g)
            return np.trapz(y_local, x_local)

        peakarea1 = get_peakarea(p1)
        peakarea2 = get_peakarea(p2)

        # Calculate ratio if both peak areas are valid
        if peakarea2 == 0 or not np.isfinite(peakarea1) or not np.isfinite(peakarea2):
            ratio = 0.0
        else:
            ratio = peakarea1 / peakarea2
            if not np.isfinite(ratio) or abs(ratio) > 100:
                ratio = 0.0
            else:
                ratio = float(np.nan_to_num(ratio, nan=0.0, posinf=0.0, neginf=0.0))

        records.append([x_pos, y_pos, ratio])

    if len(records) == 0:
        return np.array([]), coord_type

    return np.array(records), coord_type


def build_intensity_map(dfsubset):
    """
    Build integrated intensity map data for plotting using np.trapz.
    Handles both 2D positional data (X, Y or R, Z) and 1D distance data.
    """
    records = []

    for sample, grp in dfsubset.groupby("Sample"):
        # Parse positional coordinates
        if "Distance" in grp.columns:
            x_pos = grp["Distance"].iloc[0]
            y_pos = None  # No y-coordinate for Distance
            coord_type = "Distance"
        elif "X_um" in grp.columns and "Y_um" in grp.columns:
            x_pos = grp["X_um"].iloc[0]
            y_pos = grp["Y_um"].iloc[0]
            coord_type = "XY"
        elif "R_um" in grp.columns and "Z_um" in grp.columns:
            x_pos = grp["R_um"].iloc[0]
            y_pos = grp["Z_um"].iloc[0]
            coord_type = "RZ"
        else:
            continue

        # Extract Raman shift (x) and intensity (y)
        x = grp["RamanShift"].values
        y = grp["Intensity"].values

        # ✅ SORT BY X (critical for integration)
        order = np.argsort(x)
        x = x[order]
        y = y[order]

        # Calculate integrated intensity using trapezoidal rule
        total_intensity = np.trapz(y, x)

        # Append results
        if coord_type == "Distance":
            records.append([x_pos, total_intensity])
        else:
            records.append([x_pos, y_pos, total_intensity])

    # Convert records to numpy array and return
    map_data = np.array(records)
    return map_data, coord_type


def extract_cross_section_at_y(map_data, y_value, n_pixels=4):
    """
    Average the nearest Y pixels at each X to create a cross-section.

    Parameters:
        map_data (np.array): Array of [x, y, value] records (2D positional data only)
        y_value (float): The Y coordinate around which to select pixels
        n_pixels (int): Number of nearest Y pixels to average at each X

    Returns:
        np.array: Array of [x, mean_value, standard_error] rows, sorted by x
        bool: True if data was found, False otherwise
    """
    if (
        map_data is None
        or len(map_data) == 0
        or map_data.ndim != 2
        or map_data.shape[1] < 3
    ):
        return np.array([]), False
    if n_pixels < 1:
        raise ValueError("n_pixels must be at least 1")

    cross_section = []
    for x_value in np.unique(map_data[:, 0]):
        x_mask = map_data[:, 0] == x_value
        x_data = map_data[x_mask]
        nearest = np.argsort(np.abs(x_data[:, 1] - y_value), kind="stable")[:n_pixels]
        values = x_data[nearest, 2]
        finite_values = values[np.isfinite(values)]
        mean_value = np.mean(finite_values) if len(finite_values) else np.nan
        standard_error = (
            np.std(finite_values, ddof=1) / np.sqrt(len(finite_values))
            if len(finite_values) > 1
            else np.nan
        )
        cross_section.append([x_value, mean_value, standard_error])

    return np.asarray(cross_section), True


def plot_cross_section(
    map_data,
    y_value=10,
    title="Cross-section",
    label="Ratio",
    n_pixels=4,
    ylim=(0, 2.8),
):
    """
    Plot a cross-section averaging the nearest Y pixels at each X.

    Parameters:
        map_data (np.array): Array of [x, y, value] records (2D positional data only)
        y_value (float): The Y coordinate around which to select pixels
        title (str): Plot title
        label (str): Y-axis label
        n_pixels (int): Number of nearest Y pixels to average at each X
        ylim (tuple | None): Y-axis limits; None autoscales

    Returns:
        fig: Matplotlib figure object, or None if no data found
    """
    cross_data, found = extract_cross_section_at_y(map_data, y_value, n_pixels)

    if not found or len(cross_data) == 0:
        print(f"{title}: ⚠️ No data found at Y={y_value}")
        return None

    x = cross_data[:, 0]
    z = cross_data[:, 1]
    standard_error = cross_data[:, 2]

    # Remove NaNs
    valid = ~np.isnan(z)
    x, z, standard_error = x[valid], z[valid], standard_error[valid]

    if len(z) == 0:
        print(f"{title}: ⚠️ No valid values in cross-section")
        return None

    fig = plt.figure(figsize=(8, 8))
    ax = fig.add_subplot(111)

    ax.errorbar(
        x,
        z,
        yerr=standard_error,
        marker="o",
        color="black",
        ecolor="black",
        capsize=3,
    )
    ax.set_xlabel("X", fontsize=plt.rcParams["axes.labelsize"])
    ax.set_ylabel(label, fontsize=plt.rcParams["axes.labelsize"])
    ax.tick_params(axis="x", labelsize=plt.rcParams["xtick.labelsize"])
    ax.tick_params(axis="y", labelsize=plt.rcParams["ytick.labelsize"])
    x_edges = _pixel_edges(np.unique(map_data[:, 0]))
    ax.set_xlim(x_edges[0], x_edges[-1])
    if ylim is not None:
        ax.set_ylim(*ylim)
    ax.set_box_aspect(1)
    if title:
        ax.set_title(
            f"{title}\nMean of {n_pixels} nearest Y pixels\nto {y_value:.1f} µm"
        )

    plt.tight_layout()
    return fig


def plot_cross_section_comparison(
    maps,
    y_value=10,
    title="",
    label="Ratio",
    n_pixels=4,
    ylim=None,
):
    """
    Plot cross-sections of several maps on one axis with a legend.

    Parameters:
        maps (list): (name, map_data, colour) tuples; map_data is [x, y, value] records
        y_value (float): The Y coordinate around which to select pixels
        title (str): Plot title; omitted when empty
        label (str): Y-axis label
        n_pixels (int): Number of nearest Y pixels to average at each X
        ylim (tuple | None): Y-axis limits; None autoscales

    Returns:
        fig: Matplotlib figure object, or None if no data found
    """
    fig = plt.figure(figsize=(8, 8))
    ax = fig.add_subplot(111)
    x_values = []

    for name, map_data, colour in maps:
        cross_data, found = extract_cross_section_at_y(map_data, y_value, n_pixels)
        if not found or len(cross_data) == 0:
            continue
        valid = ~np.isnan(cross_data[:, 1])
        if not valid.any():
            continue
        x, z, standard_error = cross_data[valid].T
        x_values.append(np.unique(map_data[:, 0]))
        ax.errorbar(
            x,
            z,
            yerr=standard_error,
            marker="o",
            color=colour,
            ecolor=colour,
            capsize=3,
            label=name,
        )

    if not x_values:
        plt.close(fig)
        print(f"{title}: ⚠️ No valid values in cross-section at Y={y_value}")
        return None

    ax.set_xlabel("X", fontsize=plt.rcParams["axes.labelsize"])
    ax.set_ylabel(label, fontsize=plt.rcParams["axes.labelsize"])
    ax.tick_params(axis="x", labelsize=plt.rcParams["xtick.labelsize"])
    ax.tick_params(axis="y", labelsize=plt.rcParams["ytick.labelsize"])
    x_edges = _pixel_edges(np.unique(np.concatenate(x_values)))
    ax.set_xlim(x_edges[0], x_edges[-1])
    if ylim is not None:
        ax.set_ylim(*ylim)
    ax.set_box_aspect(1)
    ax.legend(fontsize=plt.rcParams["legend.fontsize"])
    if title:
        ax.set_title(title)

    plt.tight_layout()
    return fig
