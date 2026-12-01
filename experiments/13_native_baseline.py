"""
Experiment 13: Native CI/CD Baseline vs. EADF
Quantifies the configuration duplication that EADF's environment catalog
removes, by generating the *equivalent* native CI/CD configuration for the
same component set and the same four-environment promotion.

PURPOSE: Support the design-pattern claim that a single contract plus a
central catalog replaces per-component, per-environment duplicated CI/CD
configuration.

WHAT IT DOES:
1. Reads the components in components/ and the environment catalog.
2. Generates native GitHub Actions workflow YAML for the same promotion
   (one job per component × environment, each repeating binding/build/
   validate/deploy/smoke/gate steps).
3. Generates native Azure Pipelines YAML for the same promotion.
4. Compares total configuration lines for the native approach against the
   EADF configuration (one component.yaml per component + the shared
   environments/pipeline/promotion catalogs + resolved bindings).
5. Reports a duplication factor and a drift-risk proxy.

HONESTY NOTE: the native YAML here is a *representative* template, not a
production pipeline. It is meant to size the duplication, not to run.
"""

import sys
import json
import hashlib
from pathlib import Path
from datetime import datetime
from typing import Dict, List

import yaml


ENVIRONMENTS = ["dev", "sit", "uat", "prod"]

# Native CI/CD stages that every job must repeat per environment. These mirror
# the EADF pipeline stages so the comparison is like-for-like.
NATIVE_STAGES = [
    "checkout",
    "install_deps",
    "build",
    "validate",
    "deploy",
    "smoke_test",
    "evaluate_gates",
    "record_provenance",
]

# Fixed line overhead per (component, environment, pipeline) block for the
# native template. Counted explicitly so results are reproducible.
GHA_JOB_OVERHEAD = 8       # job header, runs-on, steps wrapper, env block, etc.
AZP_JOB_OVERHEAD = 8
STAGE_STEP_LINES = 4       # lines emitted per native stage step


def load_components() -> List[Dict]:
    components = []
    for comp_yaml in sorted(Path("components").glob("*/component.yaml")):
        with open(comp_yaml) as f:
            meta = yaml.safe_load(f)
        components.append({
            "name": meta["name"],
            "type": meta["type"],
            "version": meta["version"],
            "path": str(comp_yaml),
        })
    return components


def load_environments() -> Dict:
    with open("ci/env/environments.yaml") as f:
        return yaml.safe_load(f)["environments"]


def count_lines(text: str) -> int:
    return len([ln for ln in text.splitlines() if ln.strip()])


def generate_github_actions(components: List[Dict], environments: Dict) -> str:
    """Generate a native GitHub Actions workflow: one job per (component, env)."""
    lines = [
        "# Generated native GitHub Actions baseline (representative).",
        "name: native-promotion",
        "on:",
        "  workflow_dispatch:",
        "jobs:",
    ]
    for comp in components:
        for env in ENVIRONMENTS:
            env_cfg = environments.get(env, {})
            cloud = env_cfg.get("cloud", "unknown")
            region = env_cfg.get("region", "unknown")
            lines.append(f"  deploy-{comp['name']}-{env}:")
            lines.append(f"    runs-on: ubuntu-latest")
            lines.append(f"    env:")
            lines.append(f"      COMPONENT: {comp['name']}")
            lines.append(f"      VERSION: {comp['version']}")
            lines.append(f"      CLOUD: {cloud}")
            lines.append(f"      REGION: {region}")
            lines.append(f"    steps:")
            for stage in NATIVE_STAGES:
                # Each stage is repeated per component × environment.
                lines.append(f"      - name: {stage}")
                lines.append(f"        run: ./scripts/{stage}.sh {comp['name']} {env}")
    return "\n".join(lines) + "\n"


def generate_azure_pipelines(components: List[Dict], environments: Dict) -> str:
    """Generate a native Azure Pipelines baseline: one job per (component, env)."""
    lines = [
        "# Generated native Azure Pipelines baseline (representative).",
        "trigger: none",
        "jobs:",
    ]
    for comp in components:
        for env in ENVIRONMENTS:
            env_cfg = environments.get(env, {})
            cloud = env_cfg.get("cloud", "unknown")
            region = env_cfg.get("region", "unknown")
            lines.append(f"  - job: deploy_{comp['name']}_{env}")
            lines.append(f"    pool:")
            lines.append(f"      vmImage: ubuntu-latest")
            lines.append(f"    variables:")
            lines.append(f"      component: {comp['name']}")
            lines.append(f"      version: {comp['version']}")
            lines.append(f"      cloud: {cloud}")
            lines.append(f"      region: {region}")
            lines.append(f"    steps:")
            for stage in NATIVE_STAGES:
                lines.append(f"      - script: ./scripts/{stage}.sh {comp['name']} {env}")
                lines.append(f"        displayName: {stage}")
    return "\n".join(lines) + "\n"


def count_eadf_config_lines(components: List[Dict]) -> Dict[str, int]:
    """Count the EADF configuration footprint for the same promotion.

    EADF configuration = per-component descriptors + the shared catalog
    (environments, pipeline, promotion). The resolver is *code*, not
    per-deployment configuration, so it is not counted as repeated config.
    """
    per_component = 0
    for comp in components:
        per_component += count_lines(Path(comp["path"]).read_text())

    shared = 0
    for path in [
        "ci/env/environments.yaml",
        "ci/pattern/pipeline.yaml",
        "ci/pattern/promotion.yaml",
    ]:
        p = Path(path)
        if p.exists():
            shared += count_lines(p.read_text())

    return {
        "per_component_config": per_component,
        "shared_catalog_config": shared,
        "total_config": per_component + shared,
    }


def main():
    print("=" * 80)
    print("EXPERIMENT 13: Native CI/CD Baseline vs. EADF")
    print("=" * 80)
    print("\nPURPOSE:")
    print("  Quantify how much CI/CD configuration EADF removes compared to")
    print("  generating the same 4-environment promotion natively.")
    print("\nDESIGN PATTERN CLAIM:")
    print('  "A single promotion contract plus a central environment catalog')
    print('   replaces per-component, per-environment duplicated CI/CD config."')

    components = load_components()
    environments = load_environments()
    print(f"\nComponents: {len(components)}")
    for c in components:
        print(f"  - {c['name']} ({c['type']} v{c['version']})")
    print(f"Environments: {', '.join(ENVIRONMENTS)}")

    # Generate native baselines
    gha = generate_github_actions(components, environments)
    azp = generate_azure_pipelines(components, environments)

    out_dir = Path("results") / "native_baseline"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "github_actions_native.yml").write_text(gha)
    (out_dir / "azure_pipelines_native.yml").write_text(azp)

    gha_lines = count_lines(gha)
    azp_lines = count_lines(azp)

    # EADF config footprint
    eadf = count_eadf_config_lines(components)

    # Duplication factor: how many native reproduction sites per shared EADF
    # catalog does the native approach create? One job per (component × env).
    native_replication_sites = len(components) * len(ENVIRONMENTS)
    duplication_factor = round(gha_lines / max(eadf["total_config"], 1), 2)

    # Drift-risk proxy: number of independent places an environment value
    # (cloud/region) is restated in the native config vs. once in the catalog.
    env_values_native = len(components) * len(ENVIRONMENTS) * 2  # cloud + region
    env_values_eadf = len(ENVIRONMENTS) * 2  # one catalog entry per env

    results = {
        "components": [c["name"] for c in components],
        "environments": ENVIRONMENTS,
        "native_github_actions_lines": gha_lines,
        "native_azure_pipelines_lines": azp_lines,
        "native_jobs": native_replication_sites,
        "eadf_config": eadf,
        "duplication_factor_gha_vs_eadf": duplication_factor,
        "env_value_restatements_native": env_values_native,
        "env_value_restatements_eadf": env_values_eadf,
        "env_restatement_reduction": round(
            env_values_native / max(env_values_eadf, 1), 2
        ),
        "github_actions_sha256": hashlib.sha256(gha.encode()).hexdigest(),
        "azure_pipelines_sha256": hashlib.sha256(azp.encode()).hexdigest(),
        "timestamp": datetime.now().isoformat(),
    }

    with open("results/native_baseline.json", "w") as f:
        json.dump(results, f, indent=2)

    print("\n" + "-" * 80)
    print("RESULTS")
    print("-" * 80)
    print(f"Native GitHub Actions lines      : {gha_lines}")
    print(f"Native Azure Pipelines lines     : {azp_lines}")
    print(f"Native jobs (component x env)    : {native_replication_sites}")
    print(f"EADF per-component config lines  : {eadf['per_component_config']}")
    print(f"EADF shared catalog config lines : {eadf['shared_catalog_config']}")
    print(f"EADF total config lines          : {eadf['total_config']}")
    print(f"Duplication factor (GHA / EADF)  : {duplication_factor}x")
    print(f"Env-value restatements (native)  : {env_values_native}")
    print(f"Env-value restatements (EADF)    : {env_values_eadf}")
    print(f"Restatement reduction            : "
          f"{results['env_restatement_reduction']}x")
    print("-" * 80)
    print(f"Native configs written to: {out_dir}")
    print(f"Results saved to: results/native_baseline.json")
    print("=" * 80)

    if not components:
        print("\n❌ No components found; cannot compute a baseline.")
        raise SystemExit(1)

    print("\n🎉 Experiment 13 completed successfully!")


if __name__ == "__main__":
    main()
