"""
Step 1: Processing and Peak Fitting
Loads raw spectra, applies processing pipeline, fits peaks, computes ratios.
Outputs CSV files for each peak range to be used in Step 2.
"""

from pathlib import Path
import os
import subprocess
import sys
import csv
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml
import pandas as pd
import numpy as np

from src.io.loader import load_files
from src.processing.pipeline import Pipeline
from src.processing.baseline import psalsa_baseline
from src.processing.normalise import auc_normalise
from src.processing.smoothing import smooth
from src.processing.crop import crop_map_edges
from src.fitting.peak_fitter import fit_peak_range
from src.analysis.ratios import compute_ratios


def setup_output_folder(config_path):
    """Create output folder for CSV files."""
    config_dir = Path(config_path).parent
    base_name = Path(config_path).stem
    csv_folder = config_dir.parent / "csv_output" / base_name / datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_folder.mkdir(parents=True, exist_ok=True)
    return csv_folder


def save_processing_config(csv_folder, config):
    """Save the processing config to the CSV output folder for reference."""
    config_path = csv_folder / "processing_config.yaml"
    with open(config_path, "w") as f:
        yaml.dump(config, f)
    return config_path


def save_results_csv(csv_folder, range_name, results_df, config_name):
    """Save peak fitting results for a range to CSV."""
    csv_path = csv_folder / f"{config_name}_{range_name}_peaks.csv"
    results_df.to_csv(csv_path, index=False)
    print(f"✅ Saved: {csv_path}")
    return csv_path


def save_ratios_csv(csv_folder, ratios_df, config_name):
    """Save computed ratios to CSV."""
    csv_path = csv_folder / f"{config_name}_ratios.csv"
    ratios_df.to_csv(csv_path, index=False)
    print(f"✅ Saved: {csv_path}")
    return csv_path


def save_spectrum_csv(csv_folder, spectrum_df, config_name):
    """Save processed spectrum data to CSV."""
    csv_path = csv_folder / f"{config_name}_processed_spectra.csv"
    spectrum_df.to_csv(csv_path, index=False)
    print(f"✅ Saved: {csv_path}")
    return csv_path


def save_raw_spectrum_csv(csv_folder, spectrum_df, config_name):
    """Save raw spectrum data to CSV."""
    csv_path = csv_folder / f"{config_name}_raw_spectra.csv"
    spectrum_df.to_csv(csv_path, index=False)
    print(f"✅ Saved: {csv_path}")
    return csv_path


def save_manifest(csv_folder, manifest_data):
    """Save a manifest file listing all generated CSV files."""
    manifest_path = csv_folder / "manifest.yaml"
    with open(manifest_path, "w") as f:
        yaml.dump(manifest_data, f)
    print(f"✅ Saved manifest: {manifest_path}")
    return manifest_path


def run_step1(config_path):
    """Main Step 1 workflow: Load, process, fit peaks, compute ratios."""
    
    # Load config
    print(f"\n{'='*60}")
    print("STEP 1: PROCESSING AND PEAK FITTING")
    print(f"{'='*60}\n")
    
    with open(config_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    
    # Input settings
    input_config = config["input"]
    base_path = input_config.get("base_path")
    data_folder = Path(base_path) / input_config["folder"] if base_path else Path(input_config["folder"])
    
    if not data_folder.is_dir():
        raise FileNotFoundError(f"Data folder not found: {data_folder}")
    
    indices = input_config.get("indices")
    rename = input_config.get("rename")
    analysis_type = config["analysistype"]
    
    # Handle job-based parallel processing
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
            raise ValueError("input.rename must contain one name for each input.indices entry.")
        
        if len(_idx_list) > 1 and analysis_type != "positional_entexit":
            for _k, _i in enumerate(_idx_list):
                _label = rename[_k] if rename else ""
                print(f"\n##### File {_k + 1}/{len(_idx_list)}: index {_i} {_label} #####")
                subprocess.run(
                    [sys.executable, str(Path(__file__).resolve())],
                    env={**os.environ, "RAMANSPEC_JOB": f"{_i}|{_label}"},
                    cwd=os.getcwd(),
                    check=True,
                )
            print("\n✅ All files processed!")
            sys.exit(0)
    
    input_config["indices"] = indices
    input_config["rename"] = rename
    
    # Setup output folder
    csv_folder = setup_output_folder(config_path)
    config_name = Path(config_path).stem
    
    # Save config for reference
    save_processing_config(csv_folder, config)
    
    # Load data
    print(f"📂 Loading data from: {data_folder}")
    df = load_files(data_folder, indices, rename)
    print(f"✅ Loaded {len(df)} spectra")
    
    isPositional = any(col in df.columns for col in ["X_um", "Y_um", "R_um", "Z_um"])
    
    # Crop edges if needed
    crop_cfg = config.get("processing", {}).get("crop_edge_pixels", {})
    if (isPositional and analysis_type in {"positional", "positional_entexit"} 
        and crop_cfg.get("enabled", False)):
        crop_pixels = crop_cfg.get("pixels", 1)
        print(f"✂️  Cropping {crop_pixels} outer pixel(s) from positional map edges...")
        df = crop_map_edges(df, crop_pixels)
    
    # Save raw spectra
    print("💾 Saving raw spectra...")
    save_raw_spectrum_csv(csv_folder, df, config_name)
    
    # Processing pipeline
    print("\n⚙️  Applying processing pipeline...")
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
    
    # Save processed spectra
    print("💾 Saving processed spectra...")
    save_spectrum_csv(csv_folder, df_proc, config_name)
    
    # Peak fitting
    print("\n🔍 Fitting peaks...\n")
    all_results = []
    all_fit_outputs = []
    csv_files = []
    
    for range_name, r in config["peaks"]["ranges"].items():
        print(f"--- Fitting {range_name} ({r['bounds']}) ---")
        
        results, fit_outputs = fit_peak_range(
            df_proc, r["bounds"], r["peaks"], config["peaks"]["tolerance"]
        )
        
        all_results.extend(results)
        all_fit_outputs.extend(fit_outputs)
        
        # Save results for this range
        if results:
            results_df = pd.DataFrame(results)
            csv_path = save_results_csv(csv_folder, range_name, results_df, config_name)
            csv_files.append({"range": range_name, "file": str(csv_path)})
    
    # Compute ratios
    print("\n📊 Computing ratios...")
    df_peaks = pd.DataFrame(all_results)
    
    df_ratios = compute_ratios(
        df_peaks,
        config["ratios"],
        df_spectrum=df,
        intensity_threshold=config["peaks"].get("intensity_threshold", 100),
    )
    
    # Save ratios
    ratios_csv_path = save_ratios_csv(csv_folder, df_ratios, config_name)
    
    # Create manifest
    manifest = {
        "timestamp": datetime.now().isoformat(),
        "config": str(config_path),
        "data_folder": str(data_folder),
        "output_folder": str(csv_folder),
        "peak_ranges": csv_files,
        "ratios": str(ratios_csv_path),
        "processed_spectra": str(csv_folder / f"{config_name}_processed_spectra.csv"),
        "raw_spectra": str(csv_folder / f"{config_name}_raw_spectra.csv"),
        "is_positional": isPositional,
        "analysis_type": analysis_type,
    }
    
    save_manifest(csv_folder, manifest)
    
    print(f"\n{'='*60}")
    print("✅ STEP 1 COMPLETE")
    print(f"Output folder: {csv_folder}")
    print(f"{'='*60}\n")
    
    return csv_folder


if __name__ == "__main__":
    config_path = "config/config-publication.yaml"
    if len(sys.argv) > 1:
        config_path = sys.argv[1]
    
    run_step1(config_path)
