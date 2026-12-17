# Raman Spectra Analysis

A Python codebase for analysing Raman spectra, both as point spectra and area/depth maps, particularly for analysing individual peaks, peak ratios and intensity variations. Used in our research group in the context of analysing spatial variation of composition in polymer films.

# 📌 Overview

This repository provides a pipeline for analysing Raman spectroscopy data, including config-driven scripts for:
  - Bulk analysis of experimental data, e.g. peak-fitting and mapping
  - Interactive plot to alter processing and observe variations

Functions include:
- Data loading (single spectra and spatial maps)
- Multi-peak Voigt fitting
- Peak parameter extraction
- Residual-based fit validation
- Fitted peak Ratio calculations
- Automated plotting and output organisation

# 📁 Repository Structure

```
raman-spec/
│
├── config/
│   └── config.yaml          # All settings for analysis
│
├── data/                    # (ignored by git)
│   └── raw/
│       └── experiment_name/
│           ├── file1.txt
│           ├── file2.txt
│           └── ...
│
├── outputs/
│   └── experiment_name/     # Automatically created
│
├── scripts/
│   ├── run_analysis.py
│   └── interactive_plot.py
│
├── src/
│   ├── io/
│   ├── processing/
│   ├── fitting/
│   ├── analysis/
│   └── visualisation/
│
├── environment.yml
└── README.md
```

---

# 📂 Adding Experimental Data

## ✅ Where to place data

All experimental data should be placed in:

```
data/raw/<experiment_name>/
```

### Example:

```
data/raw/expt_1/
    spectrum_001.txt
    spectrum_002.txt
```

Each folder represents a **single experiment**.

---

## ✅ Supported Data Formats

The loader assumes a 2- (shift, intensity) or 4- (x,y,shift,intensity or r,z,shift,intensity) column tab-separated file as generated from a Renishaw Invia Confocal Raman microscope.

### 1. Single Spectra (2 columns)

```
RamanShift    Intensity
100           123
101           130
...
```

- First column → Raman shift (cm⁻¹)
- Second column → intensity

---

### 2. Spatial Mapping Data (4 columns)

```
X    Y    RamanShift    Intensity
0    0    100           123
0    0    101           130
...
```
OR

```
R    Z    RamanShift    Intensity
0    0    100           123
0    0    101           130
...
```

- Includes spatial coordinates (µm)
- Automatically normalised (e.g. X, Y shifted to origin)

---

## ⚠️ Data Requirements

- Files must be `.txt`
- Columns separated by whitespace or tabs
- No headers required (auto-handled)
- Spectra should be continuous in Raman shift

---

# ⚙️ Configuration

All behaviour is defined in:

```
config/config.yaml
```

## Example

```yaml
input:
  folder: data/raw/expt_1
  indices: [0,1,4,8] # extract just the files at these indices
  rename: ['Point 1', 'Point 2', 'Point 5', 'Point 9']
  
analysistype: 'non-positional' # 'positional' or 'non-positional'

plotting:
  focus_range: [300, 3000]
  offset:
      enabled: true
      step: 0.0012  # vertical offset between spectra
  mappingmode: "pixel" # "pixel", "scatter", "interp" or "hybrid"

processing:
  baseline: true
  normalize: true
  smoothing: false
  show_baseline: true

peaks:
  tolerance: 0.5

  ranges:
    range1:
      bounds: [700, 800]
      peaks: [710,756, 780]

    range2:
      bounds: [1680, 1750]
      peaks: [1715]

ratios:
  - [1715, 756]
```

---

# ▶️ Running the Analysis

## Load environment
```bash
git clone https://github.com/Cambridge-PAM/RamanSpec
cd RamanSpec
conda env create -f environment.yml
conda activate ramanspec-env
```

---

## Restructured Two-Step Workflow (Recommended)

The analysis can now be run in two separate steps:

### Step 1: Processing & Peak Fitting (output CSVs)
```bash
python scripts/run_analysis.py --step1 config/config-publication.yaml
```

This:
1. Loads raw data
2. Applies processing pipeline (baseline, normalization, smoothing)
3. Fits peaks to each range
4. Computes peak ratios
5. **Outputs CSV files** to `csv_output/<config_name>/<TIMESTAMP>/`

### Step 2: Plotting & Maps (read CSVs, generate plots)
```bash
python scripts/run_analysis.py --step2 csv_output/config-publication/<TIMESTAMP>
```

This:
1. Loads CSV files from Step 1
2. Applies plotting configuration
3. Generates spectra plots, peak intensity plots, ratio plots
4. Generates maps (ratio maps, peak parameter maps, intensity maps)
5. **Outputs plots** to `<csv_folder>/plots/`

### Benefits of Two-Step Workflow

✅ **Reuse processed data** - Run plotting multiple times without refitting peaks  
✅ **Faster iteration** - Skip expensive peak fitting when tweaking plots  
✅ **Data export** - CSV files available for custom analysis  
✅ **Flexible timing** - Process data now, plot later  
✅ **Custom plotting configs** - Different plot styles without reprocessing

### Example: Iterate on Plotting

```bash
# Once: heavy processing
python scripts/run_analysis.py --step1 config/config-publication.yaml
CSV_DIR="csv_output/config-publication/20231215_143022"

# Many times: quick plotting with different settings
python scripts/run_analysis.py --step2 $CSV_DIR config/plotting-v1.yaml
python scripts/run_analysis.py --step2 $CSV_DIR config/plotting-v2.yaml
python scripts/run_analysis.py --step2 $CSV_DIR config/plotting-v3.yaml
```

See **[WORKFLOW_QUICK_START.md](WORKFLOW_QUICK_START.md)** for more examples.

---

## Full Pipeline (Backward Compatible)

```bash
python scripts/run_analysis.py
```

This runs Step 1 and Step 2 automatically in sequence (original behavior).

Equivalent to:
```bash
python scripts/run_analysis.py --full config/config-publication.yaml
```

---

## Interactive plotting

```bash
python scripts/interactive_plot.py
```

Features:
- Raw vs processed comparison
- Linked zoom
- Pipeline debugging



# 🔬 Peak Fitting

- Uses Voigt functions (Gaussian + Lorentzian)
- Fits multiple peaks per region
- Applies centre constraints (± tolerance)

Each fit includes:
- Data points
- Individual peaks
- Total fit
- Residuals (fit quality check)

---

# 📈 Ratio Analysis

Ratios are computed from integrated peak areas:

```yaml
ratios:
  - [681, 669]
```

Outputs include:
- Table of ratios
- Comparison plots

## Positional entrance/exit maps

Set `analysistype: 'positional_entexit'` and define the entrance/exit sample
pairs in `entexit_pairs`. For example:

```yaml
analysistype: 'positional_entexit'
entexit_pairs:
  - ['TEP_Ent', 'TEP_Exit']
  - ['MEP_Ent', 'MEP_Exit']
```

The split maps label the two halves `Ent` and `Exit`, while retaining the
configured sample names in output data and filenames. Ratio and peak-area maps
also produce separate entrance and exit cross-section plots. At each X, the
cross-sections average the values of the four pixels whose Y coordinates are
closest to **Y = 10 µm** and **Y = 0 µm**, respectively. If edge cropping
removes Y = 0, the Y = 0 cross-section uses the nearest remaining pixels.
The plots use **X** on the horizontal axis and the map
value (for example, `Ratio`) on the vertical axis, with no value-based point
coloring or colorbar. Error bars show the standard error of the mean across the
selected pixels at each X. All cross-sections use vertical limits of 0–2.8,
including peak-area plots; values outside this range are not visible.

The split maps, difference maps and square cross-section plots use the same
physical X-coordinate scale in µm. Split maps also use physical Y coordinates
in µm and require matching entrance and exit X and Y coordinates. X and Y
map ticks use the same interval in µm. Cross-section output filenames include
`_xsect_y10_` or `_xsect_y0_` followed by `ent` or `exit`.
Configure the pairs and ratios in `config/config-publication.yaml` for the
publication analysis workflow.

### Processing and interpretation

Each map pixel is processed independently. Depending on the `processing`
settings, the pipeline crops map edges, corrects the baseline, normalizes each
spectrum, and optionally smooths it before fitting Voigt peaks in the
configured peak ranges. Peak-area ratios are calculated per pixel from the
fitted peak areas.

The raw spectrum's integrated intensity is checked against
`peaks.intensity_threshold`. A ratio is recorded as zero if the signal is
below this threshold, either peak is not matched within `peaks.tolerance`, the
denominator is zero or non-finite, or the ratio magnitude exceeds 100. Treat
these zeros as invalid/missing measurements, not as measured zero ratios.

Split maps show the entrance in the bottom-left and exit in the top-right,
using a shared color scale. Difference maps show Exit − Ent on a symmetric
scale centered at zero, using pixels present in both maps. The maps are
compared by grid position and assume matching grids; they are not registered
or statistically compared. `positional_entexit` requires 2D spatial data, not
line scans.

# 👤 Author

Tom Williamson
