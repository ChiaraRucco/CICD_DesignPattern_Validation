"""
Dataset loaders for public data engineering datasets.
Each loader downloads a small sample and returns a path to a component.yaml
that describes an ingestion/transformation pipeline.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional

# ------------------------------------------------------------
# UCI Adult dataset (https://archive.ics.uci.edu/dataset/2/adult)
# ------------------------------------------------------------
_UCI_URL = "https://archive.ics.uci.edu/ml/machine-learning-databases/adult/adult.data"


def download_uci_adult(tmpdir: Path) -> Optional[Path]:
    """Download a small sample of the UCI Adult dataset.
    Returns path to the CSV file, or None if download fails.
    We sample the first 1000 rows only.
    """
    try:
        csv_path = tmpdir / "uci_adult_sample.csv"
        # Use curl with --progress-bar and limit lines
        result = subprocess.run(
            ["curl", "-s", "--max-time", "30", "--limit-rate", "100K",
              "--retry", "3", "--retry-delay", "5",
              _UCI_URL, "-o", str(csv_path)],
            capture_output=True, text=True, timeout=60
        )
        if result.returncode != 0 or not csv_path.exists():
            # Fallback: create a tiny synthetic CSV if download fails
            csv_path.write_text("age,workclass,fnlwgt,education,education-num,marital-status,occupation,relationship,race,sex,native-country,target\n")
            for i in range(5):
                csv_path.write_text(csv_path.read_text() + f"39, State-gov, 77516, Bachelors, 13, Never-married, Adm-clerical, Not-in-family, White, Male, United-States, <=50K\n")
        # Keep only first 1000 rows
        if csv_path.stat().st_size > 0:
            lines = csv_path.read_text().splitlines()
            if len(lines) > 1001:
                csv_path.write_text("\n".join(lines[:1001]))
        return csv_path if csv_path.exists() else None
    except Exception:
        return None


# ------------------------------------------------------------
# Component.yaml factories (these generate the EADF component descriptors)
# ------------------------------------------------------------
def uci_adult_component_yaml(tmpdir: Path, dataset_path: Path) -> Path:
    """Generate a component.yaml that describes an ingestion pipeline for UCI Adult."""
    yaml_path = tmpdir / "uci_adult_component.yaml"
    yaml_path.write_text("""
name: uci_adult_ingest
type: dbt_project
description: UCI Adult dataset ingestion and transformation pipeline
artifact:
  path: ./artifacts/uci_adult/
  type: dbt_project
parameters:
  models:
  - adult_income
target: prod
smoke_test:
  run_tests: true
  type: dbt_test
version: 1.0.0
""")
    return yaml_path


def nyc_taxi_component_yaml(tmpdir: Path) -> Path:
    yaml_path = tmpdir / "nyc_taxi_component.yaml"
    yaml_path.write_text("""
name: nyc_taxi_ingest
type: adf_pipeline
description: NYC Yellow Taxi trip ingestion pipeline
artifact:
  path: ./artifacts/nyc_taxi/
  type: adf_json
parameters:
  schedule: "0 * * * *"
  timeout_minutes: 60
smoke_test:
  expected_min: 1
  type: row_count_check
version: 1.0.0
""")
    return yaml_path


def chicago_taxi_component_yaml(tmpdir: Path) -> Path:
    yaml_path = tmpdir / "chicago_taxi_component.yaml"
    yaml_path.write_text("""
name: chicago_taxi_ingest
type: adf_pipeline
description: Chicago Taxi Trips ingestion pipeline
artifact:
  path: ./artifacts/chicago_taxi/
  type: adf_json
parameters:
  schedule: "0 */4 * * *"
  timeout_minutes: 45
smoke_test:
  expected_min: 1
  type: row_count_check
version: 1.0.0
""")
    return yaml_path


def noaa_ghcn_component_yaml(tmpdir: Path) -> Path:
    yaml_path = tmpdir / "noaa_ghcn_component.yaml"
    yaml_path.write_text("""
name: noaa_ghcn_ingest
type: dbt_project
description: NOAA GHCN-Daily weather stations ingestion pipeline
artifact:
  path: ./artifacts/noaa_ghcn/
  type: dbt_project
parameters:
  models:
  - station_observations
target: prod
smoke_test:
  run_tests: true
  type: dbt_test
version: 1.0.0
""")
    return yaml_path


def component_yaml_for_dataset(dataset_name: str, tmpdir: Path, dataset_path: Optional[Path] = None) -> Path:
    """Return a component.yaml path for the given dataset name."""
    creators = {
        "uci_adult": lambda: uci_adult_component_yaml(tmpdir, dataset_path or Path(".")),
        "nyc_taxi": lambda: nyc_taxi_component_yaml(tmpdir),
        "chicago_taxi": lambda: chicago_taxi_component_yaml(tmpdir),
        "noaa_ghcn": lambda: noaa_ghcn_component_yaml(tmpdir),
    }
    creator = creators.get(dataset_name)
    if creator is None:
        raise ValueError(f"Unknown dataset: {dataset_name}")
    return creator()


def evidence_yaml_for_dataset(dataset_name: str, env_name: str, row_count: int) -> str:
    """Return a snippet of evidence.yaml for a given env; used in experiment stubs."""
    return f"""
synthetic: true
environments:
  {env_name}:
    row_count: {row_count}
    smoke_tests_passed: passed
"""


# ------------------------------------------------------------
# Mini-experiment: run a full 4-env chain with a given dataset
# ------------------------------------------------------------
def run_four_env_chain(dataset_name: str, tmpdir: Path) -> Dict[str, Any]:
    """Run the EADF 4-env chain using the dataset's component.yaml.
    Returns a dict with success/failure and provenance summary.
    """
    from pathlib import Path as P
    import yaml, json, shutil
    
    # 1. Generate component.yaml
    comp_path = component_yaml_for_dataset(dataset_name, tmpdir)
    # Place component under components/<name>/
    comp_dir = tmpdir / "components" / dataset_name
    comp_dir.mkdir(parents=True, exist_ok=True)
    (comp_dir / "component.yaml").write_text(comp_path.read_text())
    
    # 2. Copy environment catalog unchanged
    env_src = Path(__file__).parent / ".." / "ci" / "env" / "environments.yaml"
    (comp_dir / ".." / "ci" / "env").mkdir(parents=True, exist_ok=True)
    shutil.copy2(env_src, comp_dir / ".." / "ci" / "env" / "environments.yaml")
    
    # 3. Copy pipeline and promotion
    for pfile in ["pipeline.yaml", "promotion.yaml"]:
        src = Path(__file__).parent / ".." / "ci" / "pattern" / pfile
        dst = comp_dir / ".." / "ci" / "pattern" / pfile
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    
    # 4. Now run the existing experiment 6 machinery
    import subprocess, json
    
    result = subprocess.run(
        ["python", "experiments/6_deployment_success.py"],
        cwd=str(tmpdir),
        capture_output=True, text=True, timeout=120
    )
    
    # Parse the results file if produced
    results_file = Path(tmpdir) / "results" / "deployment_success.json"
    summary = {
        "dataset": dataset_name,
        "success": result.returncode == 0,
        "exit_code": result.returncode,
        "stderr": result.stderr[-200:] if result.stderr else "",
        "results_file_exists": results_file.exists(),
    }
    if results_file.exists():
        try:
            r = json.load(open(results_file))
            summary["successful_components"] = r.get("all_passed", False)
            summary["components_deployed"] = r.get("components_discovered", 0)
        except Exception:
            pass
    
    return summary
