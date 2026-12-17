"""
Main Analysis Runner
Supports three modes:
1. Full pipeline (old behavior): process, fit peaks, and plot in one run
2. Step 1 only: process and fit peaks, output CSVs
3. Step 2 only: load CSVs and generate plots
"""

from pathlib import Path
import os
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml


def main():
    # Determine which mode to run
    if len(sys.argv) > 1:
        arg = sys.argv[1]

        if arg in ["--step1", "step1"]:
            # Run only Step 1 (process and fit)
            config_path = (
                sys.argv[2] if len(sys.argv) > 2 else "config/config-publication.yaml"
            )
            from step1_process_and_fit import run_step1

            run_step1(config_path)

        elif arg in ["--step2", "step2"]:
            # Run only Step 2 (plot and cross-sections)
            if len(sys.argv) < 3:
                print(
                    "Usage: python run_analysis.py --step2 <csv_folder> [plotting_config.yaml]"
                )
                sys.exit(1)
            csv_folder = sys.argv[2]
            plotting_config = sys.argv[3] if len(sys.argv) > 3 else None
            from step2_plot_and_cross_sections import run_step2

            run_step2(csv_folder, plotting_config)

        elif arg in ["--full", "full"]:
            # Run full pipeline (Step 1 + Step 2)
            config_path = (
                sys.argv[2] if len(sys.argv) > 2 else "config/config-publication.yaml"
            )
            plotting_config = sys.argv[3] if len(sys.argv) > 3 else None
            from step1_process_and_fit import run_step1
            from step2_plot_and_cross_sections import run_step2

            csv_folder = run_step1(config_path)
            run_step2(str(csv_folder), plotting_config)

        else:
            print_help()
            sys.exit(1)
    else:
        # Default: run full pipeline (backward compatible)
        from step1_process_and_fit import run_step1
        from step2_plot_and_cross_sections import run_step2

        csv_folder = run_step1("config/config-publication.yaml")
        run_step2(str(csv_folder))


def print_help():
    help_text = """
╔════════════════════════════════════════════════════════════════╗
║           RAMANSPEC - Analysis Workflow                        ║
╚════════════════════════════════════════════════════════════════╝

USAGE:
  python run_analysis.py [MODE] [OPTIONS]

MODES:

  (no args)
    Run full pipeline: process → fit peaks → plot
    Uses: config/config-publication.yaml
    
  --full [config.yaml] [plotting-config.yaml]
    Run full pipeline explicitly
    
  --step1 [config.yaml]
    Run Step 1 only: Process data and fit peaks
    Outputs CSV files to: csv_output/<config_name>/TIMESTAMP/
    
  --step2 <csv_folder> [plotting-config.yaml]
    Run Step 2 only: Load CSVs and generate plots
    Plots output to: <csv_folder>/plots/

EXAMPLES:

  # Default: run full pipeline
  python run_analysis.py

  # Run full pipeline with custom config
  python run_analysis.py --full config/my-config.yaml

  # Run only processing and peak fitting
  python run_analysis.py --step1 config/config-publication.yaml

  # Run plotting on previously generated CSVs
  python run_analysis.py --step2 csv_output/config-publication/20231215_143022

  # Run plotting with custom plotting config
  python run_analysis.py --step2 csv_output/config-publication/20231215_143022 config/custom-plotting.yaml

  # Full pipeline with custom plotting
  python run_analysis.py --full config/config-publication.yaml config/custom-plotting.yaml

CONFIG FILES:

  - config/config-publication.yaml: Main processing config
    Contains: input, processing, peaks, ratios, analysistype, plotting
    
  - config/config-plotting-template.yaml: Example Step 2 config
    Contains: plotting, ratios, peaks (overrides from config-publication.yaml)
    Optional for Step 2 - omit to use defaults from Step 1

WORKFLOW:

  Step 1: Processing & Peak Fitting
  ├─ Load raw spectra
  ├─ Crop edges (if enabled)
  ├─ Apply processing (baseline, normalisation, smoothing)
  ├─ Fit peaks to each range
  ├─ Compute peak ratios
  └─ Output CSVs: peaks per range, ratios, raw/processed spectra

  Step 2: Plotting & Cross-Sections
  ├─ Load CSVs from Step 1
  ├─ Apply (optional) plotting config overrides
  ├─ Generate spectra plots (raw, processed)
  ├─ Generate peak intensity plots
  ├─ Generate ratio plots
  ├─ Generate maps (positional data):
  │  ├─ Ratio maps
  │  ├─ Peak parameter maps
  │  ├─ Intensity maps
  │  └─ Split entrance/exit maps (if positional_entexit)
  └─ Output plots to: <csv_folder>/plots/

ADVANTAGES OF TWO-STEP WORKFLOW:

  ✓ Separate concerns: fitting vs. visualization
  ✓ Reuse processed data: run step2 multiple times with different plotting configs
  ✓ Faster iteration: skip time-consuming peak fitting
  ✓ Flexible timing: process data now, plot later
  ✓ Parallelizable: multiple step1 runs can feed into single step2
"""
    print(help_text)


if __name__ == "__main__":
    main()
