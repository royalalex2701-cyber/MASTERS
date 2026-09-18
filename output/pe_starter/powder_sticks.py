"""Generate ideal powder XRD sticks, not a fibre-pattern fit or Rietveld refinement."""
import argparse
import csv
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cif")
    parser.add_argument("--wavelength", type=float, required=True, help="X-ray wavelength, angstrom")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.wavelength <= 0:
        raise ValueError("波长必须大于零。")
    try:
        from pymatgen.core import Structure
        from pymatgen.analysis.diffraction.xrd import XRDCalculator
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as e:
        raise ValueError("此步骤需要 pymatgen 及绘图依赖，请先按说明安装附加环境。") from e
    structure = Structure.from_file(args.cif)
    pattern = XRDCalculator(wavelength=args.wavelength, symprec=0).get_pattern(
        structure, two_theta_range=(0, 90), scaled=True)
    out = Path(args.out)
    if out.exists():
        raise ValueError("输出目录已存在，请另选目录。")
    out.mkdir(parents=True)
    with (out / "simulated_sticks.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["two_theta_deg", "relative_intensity_max100", "d_angstrom", "hkl_groups"])
        for t, y, d, h in zip(pattern.x, pattern.y, pattern.d_hkls, pattern.hkls):
            writer.writerow([float(t), float(y), float(d), repr(h)])
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.vlines(pattern.x, 0, pattern.y, color="#166879", linewidth=1.5)
    ax.set(xlabel="2 theta (degree)", ylabel="Relative intensity (max = 100)",
           title="Simulated ideal powder XRD; no experimental data", xlim=(0, 90), ylim=(0, 110))
    fig.tight_layout()
    fig.savefig(out / "simulated_sticks.png", dpi=180)
    plt.close(fig)
    meta = {"input_cif": str(args.cif), "wavelength_angstrom": args.wavelength,
            "experimental_data_used": False, "model": "ideal random powder, kinematic X-ray scattering",
            "excluded": ["texture", "instrumental broadening", "amorphous background", "fibre geometry"],
            "not_comparable_directly_to": "Tashiro fibre Fobs table"}
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已保存模拟粉末峰表：{out}；未进行实验拟合。")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"未完成：{exc}", file=sys.stderr)
        sys.exit(1)
