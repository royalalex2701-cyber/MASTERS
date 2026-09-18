"""Read a converged QE BFGS output with ASE. Does not run QE or validate chemistry."""
import argparse
import json
import math
from pathlib import Path
import re
import sys


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input")
    p.add_argument("--out", required=True)
    p.add_argument("--max-force", type=float, default=0.011,
                   help="Force acceptance limit in eV/angstrom")
    args = p.parse_args()
    source = Path(args.input)
    text = source.read_text(encoding="utf-8", errors="replace")
    if "JOB DONE." not in text or not re.search(r"bfgs converged", text, re.I):
        raise ValueError("输出未同时包含正常结束和 BFGS 收敛记录；不会当作已完成结构。")
    if re.search(r"Error in routine|convergence NOT achieved", text, re.I):
        raise ValueError("输出包含计算错误或未收敛步骤，请人工检查后重新运行。")
    try:
        from ase.io import read, write
    except ImportError as e:
        raise ValueError("此步骤需要 ASE，请先按说明安装附加环境。") from e
    atoms = read(source, format="espresso-out", index=-1)
    energy = float(atoms.get_potential_energy())
    forces = atoms.get_forces()
    fmax = max(math.sqrt(sum(float(t) ** 2 for t in row)) for row in forces)
    if not math.isfinite(energy) or not math.isfinite(fmax) or fmax > args.max_force:
        raise ValueError(f"能量无效或最大力 {fmax} eV/Å 超出阈值，请检查实际收敛状态。")
    symbols = atoms.get_chemical_symbols()
    if sorted(symbols) != sorted(["C"] * 4 + ["H"] * 8):
        raise ValueError("本教学后处理仅接受 C4H8 晶胞。")
    out = Path(args.out)
    if out.exists():
        raise ValueError("输出目录已存在，请另选目录。")
    out.mkdir(parents=True)
    write(out / "final.cif", atoms, format="cif")
    write(out / "final.json", atoms, format="json")
    report = {"source": str(source), "energy_eV_cell": energy,
              "energy_eV_per_CH2": energy / 4, "energy_eV_per_C2H4": energy / 2,
              "max_force_eV_per_angstrom": fmax, "volume_angstrom3": float(atoms.get_volume()),
              "number_of_atoms": len(atoms), "topology_checked": False,
              "experimental_fit_performed": False,
              "note": "Numeric convergence and composition checked; inspect periodic chemistry separately."}
    (out / "energy.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已保存最终结构及能量：{out}。仍需复查周期连接和实验匹配。")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"未完成：{exc}", file=sys.stderr)
        sys.exit(1)
