"""MASTERS 重复单元定义的图形化编辑器。"""

from __future__ import annotations

import json
import re
import tkinter as tk
from copy import deepcopy
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from .polymer_definition import validate_polymer_definition
from .ui_theme import (
    BG, BLUE, BLUE_DARK, BORDER, BORDER_SUBTLE, FONT_UI, GREEN, INK, MUTED,
    PANEL, RED, SURFACE, SURFACE_ELEVATED, TEXT_SECONDARY,
)


def _safe_id(value: str, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_.:-]+", "_", value.strip()).strip("_")
    if not text or not text[0].isalpha():
        text = fallback + ("_" + text if text else "")
    return text


class PolymerDefinitionEditor(tk.Toplevel):
    """以表格方式编辑原子、键和周期连接端口。"""

    def __init__(
        self,
        parent: tk.Misc,
        schema_path: str | Path,
        initial: dict[str, Any] | None,
        on_saved: Callable[[Path, dict[str, Any]], None],
        initial_dir: str | Path,
    ) -> None:
        super().__init__(parent)
        self.schema_path = Path(schema_path)
        self.on_saved = on_saved
        self.initial_dir = Path(initial_dir)
        self.payload = deepcopy(initial) if initial else {}
        self.title("MASTERS · 重复单元图形化编辑器")
        self.geometry("1120x760")
        self.minsize(960, 680)
        self.configure(bg=BG)
        self.transient(parent)
        self.grab_set()
        self._style()
        self._build()
        self._load_initial()

    def _style(self) -> None:
        style = ttk.Style(self)
        style.configure("Editor.TNotebook", background=BG, borderwidth=0)
        style.configure("Editor.TNotebook.Tab", font=(FONT_UI, 10, "bold"), padding=(18, 10), background=SURFACE, foreground=TEXT_SECONDARY, borderwidth=0)
        style.map("Editor.TNotebook.Tab", background=[("selected", SURFACE_ELEVATED), ("active", SURFACE_ELEVATED)], foreground=[("selected", BLUE)])
        style.configure("Editor.Treeview", rowheight=30, font=(FONT_UI, 9), background=PANEL, fieldbackground=PANEL, foreground=INK, bordercolor=BORDER_SUBTLE)
        style.configure("Editor.Treeview.Heading", font=(FONT_UI, 9, "bold"), background=SURFACE_ELEVATED, foreground=TEXT_SECONDARY, relief="flat", borderwidth=0)

    def _build(self) -> None:
        header = tk.Frame(self, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        header.pack(fill="x")
        tk.Label(header, text="MOLECULAR GRAPH EDITOR", font=("Segoe UI", 9, "bold"), fg=BLUE, bg=PANEL).pack(anchor="w", padx=24, pady=(15, 2))
        tk.Label(header, text="重复单元与周期连接位点", font=("Microsoft YaHei UI", 18, "bold"), fg=INK, bg=PANEL).pack(anchor="w", padx=24)
        tk.Label(
            header,
            text="依次填写基本信息、原子、单元内化学键和跨晶胞连接端口。保存前会执行机器检查。",
            font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL,
        ).pack(anchor="w", padx=24, pady=(4, 14))

        self.notebook = ttk.Notebook(self, style="Editor.TNotebook")
        self.notebook.pack(fill="both", expand=True, padx=18, pady=14)
        self.basic_tab = tk.Frame(self.notebook, bg=PANEL)
        self.atom_tab = tk.Frame(self.notebook, bg=PANEL)
        self.bond_tab = tk.Frame(self.notebook, bg=PANEL)
        self.port_tab = tk.Frame(self.notebook, bg=PANEL)
        self.notebook.add(self.basic_tab, text="1  基本信息")
        self.notebook.add(self.atom_tab, text="2  原子")
        self.notebook.add(self.bond_tab, text="3  化学键")
        self.notebook.add(self.port_tab, text="4  连接端口")
        self._build_basic()
        self.atom_tree, self.atom_entries = self._build_table_tab(
            self.atom_tab,
            "重复单元包含哪些原子",
            "氢原子也应列出；若只有重原子，请在后续补氢步骤中处理。",
            (("atom_id", "原子ID", 170), ("element", "元素", 100), ("formal_charge", "形式电荷", 110)),
        )
        self.bond_tree, self.bond_entries = self._build_table_tab(
            self.bond_tab,
            "重复单元内部怎样成键",
            "只填写本重复单元内部的键；跨相邻晶胞的键由连接端口表达。",
            (("bond_id", "键ID", 170), ("atom_1", "原子1", 120), ("atom_2", "原子2", 120), ("order", "键级", 80), ("aromatic", "芳香键 true/false", 130)),
        )
        self.port_tree, self.port_entries = self._build_table_tab(
            self.port_tab,
            "无限周期链从哪里连接",
            "例如 tail 沿 c 轴前进一个晶胞连接 head：平移填写 0,0,1。",
            (("port_id", "端口ID", 125), ("atom_id", "连接原子", 125), ("connects_to_port", "目标端口", 125), ("bond_order", "键级", 80), ("translation", "晶胞平移", 130)),
        )

        footer = tk.Frame(self, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        footer.pack(fill="x", side="bottom")
        self.status_label = tk.Label(footer, text="尚未验证", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL)
        self.status_label.pack(side="left", padx=20, pady=13)
        tk.Button(footer, text="取消", command=self.destroy, bg=SURFACE, fg=INK, relief="flat", padx=18, pady=8).pack(side="right", padx=(6, 18), pady=8)
        tk.Button(footer, text="验证并保存", command=self._validate_and_save, bg=BLUE_DARK, fg="white", activebackground=BLUE, relief="flat", padx=20, pady=8, font=("Microsoft YaHei UI", 9, "bold")).pack(side="right", pady=8)
        tk.Button(footer, text="只验证", command=self._validate_only, bg=SURFACE, fg=BLUE, relief="flat", padx=18, pady=8).pack(side="right", padx=6, pady=8)

    def _labeled_entry(self, parent: tk.Widget, label: str, row: int, column: int, width: int = 32) -> tk.Entry:
        box = tk.Frame(parent, bg=PANEL)
        box.grid(row=row, column=column, sticky="ew", padx=12, pady=8)
        tk.Label(box, text=label, font=("Microsoft YaHei UI", 9, "bold"), fg=MUTED, bg=PANEL).pack(anchor="w", pady=(0, 4))
        entry = tk.Entry(box, width=width, font=("Microsoft YaHei UI", 10), bg=SURFACE, fg=INK, insertbackground=INK, relief="flat", highlightbackground=BORDER, highlightthickness=1)
        entry.pack(fill="x", ipady=7)
        parent.grid_columnconfigure(column, weight=1)
        return entry

    def _build_basic(self) -> None:
        tk.Label(self.basic_tab, text="聚合物与重复单元的身份信息", font=("Microsoft YaHei UI", 14, "bold"), fg=INK, bg=PANEL).grid(row=0, column=0, columnspan=2, sticky="w", padx=18, pady=(20, 4))
        tk.Label(self.basic_tab, text="名称和别名用于与文献记录自动匹配；重复式用于人工核对。", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).grid(row=1, column=0, columnspan=2, sticky="w", padx=18, pady=(0, 12))
        self.basic_entries: dict[str, tk.Entry] = {}
        specs = [
            ("polymer_name", "聚合物名称 *", 2, 0), ("aliases", "别名/缩写（逗号分隔）", 2, 1),
            ("definition_id", "定义ID *", 3, 0), ("formula", "重复单元分子式 *", 3, 1),
            ("sequence_rule", "序列规则 *", 4, 0), ("target_conformation", "目标链构象", 4, 1),
            ("regioregularity", "区域规整性 *", 5, 0), ("tacticity", "立构规整性 *", 5, 1),
        ]
        for key, label, row, column in specs:
            self.basic_entries[key] = self._labeled_entry(self.basic_tab, label, row, column)

    def _build_table_tab(
        self,
        tab: tk.Frame,
        title: str,
        note: str,
        columns: tuple[tuple[str, str, int], ...],
    ) -> tuple[ttk.Treeview, dict[str, tk.Entry]]:
        tk.Label(tab, text=title, font=("Microsoft YaHei UI", 14, "bold"), fg=INK, bg=PANEL).pack(anchor="w", padx=18, pady=(18, 3))
        tk.Label(tab, text=note, font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).pack(anchor="w", padx=18, pady=(0, 10))
        tree = ttk.Treeview(tab, columns=[item[0] for item in columns], show="headings", height=10, style="Editor.Treeview")
        for key, label, width in columns:
            tree.heading(key, text=label)
            tree.column(key, width=width, anchor="center")
        tree.pack(fill="both", expand=True, padx=18)
        form = tk.Frame(tab, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        form.pack(fill="x", padx=18, pady=12)
        entries: dict[str, tk.Entry] = {}
        for index, (key, label, _width) in enumerate(columns):
            field = tk.Frame(form, bg=SURFACE)
            field.grid(row=0, column=index, sticky="ew", padx=7, pady=8)
            form.grid_columnconfigure(index, weight=1)
            tk.Label(field, text=label, font=("Microsoft YaHei UI", 8, "bold"), fg=MUTED, bg=SURFACE).pack(anchor="w")
            entry = tk.Entry(field, bg=PANEL, fg=INK, insertbackground=INK, relief="flat", highlightbackground=BORDER, highlightthickness=1)
            entry.pack(fill="x", ipady=5, pady=(3, 0))
            entries[key] = entry
        buttons = tk.Frame(form, bg=SURFACE)
        buttons.grid(row=1, column=0, columnspan=len(columns), sticky="w", padx=7, pady=(0, 8))
        tk.Button(buttons, text="添加", command=lambda t=tree, e=entries: self._add_row(t, e), bg=BLUE_DARK, fg="white", relief="flat", padx=15, pady=6).pack(side="left")
        tk.Button(buttons, text="更新选中", command=lambda t=tree, e=entries: self._update_row(t, e), bg=PANEL, fg=BLUE, relief="flat", padx=15, pady=6).pack(side="left", padx=6)
        tk.Button(buttons, text="删除选中", command=lambda t=tree: self._delete_rows(t), bg=PANEL, fg=RED, relief="flat", padx=15, pady=6).pack(side="left")
        tree.bind("<<TreeviewSelect>>", lambda _event, t=tree, e=entries: self._fill_form(t, e))
        return tree, entries

    @staticmethod
    def _add_row(tree: ttk.Treeview, entries: dict[str, tk.Entry]) -> None:
        values = [entry.get().strip() for entry in entries.values()]
        if not all(values):
            messagebox.showwarning("信息不完整", "请填写这一行的全部字段。", parent=tree.winfo_toplevel())
            return
        tree.insert("", "end", values=values)
        for entry in entries.values():
            entry.delete(0, "end")

    @staticmethod
    def _update_row(tree: ttk.Treeview, entries: dict[str, tk.Entry]) -> None:
        selected = tree.selection()
        if len(selected) != 1:
            messagebox.showwarning("请选择一行", "请先选择需要更新的一行。", parent=tree.winfo_toplevel())
            return
        values = [entry.get().strip() for entry in entries.values()]
        if not all(values):
            messagebox.showwarning("信息不完整", "请填写这一行的全部字段。", parent=tree.winfo_toplevel())
            return
        tree.item(selected[0], values=values)

    @staticmethod
    def _delete_rows(tree: ttk.Treeview) -> None:
        for item in tree.selection():
            tree.delete(item)

    @staticmethod
    def _fill_form(tree: ttk.Treeview, entries: dict[str, tk.Entry]) -> None:
        selected = tree.selection()
        if len(selected) != 1:
            return
        values = tree.item(selected[0], "values")
        for entry, value in zip(entries.values(), values):
            entry.delete(0, "end")
            entry.insert(0, value)

    def _load_initial(self) -> None:
        payload = self.payload
        graph = payload.get("repeat_graph") or {}
        values = {
            "polymer_name": payload.get("polymer_name", ""),
            "aliases": ", ".join(payload.get("aliases") or []),
            "definition_id": payload.get("definition_id", ""),
            "formula": graph.get("formula", ""),
            "sequence_rule": payload.get("sequence_rule", "linear head-to-tail homopolymer"),
            "target_conformation": payload.get("target_conformation") or "",
            "regioregularity": payload.get("regioregularity", "unknown"),
            "tacticity": payload.get("tacticity", "unknown"),
        }
        for key, value in values.items():
            self.basic_entries[key].insert(0, str(value))
        for atom in graph.get("atoms") or []:
            self.atom_tree.insert("", "end", values=(atom.get("atom_id"), atom.get("element"), atom.get("formal_charge", 0)))
        for bond in graph.get("bonds") or []:
            aromatic = "true" if bond.get("aromatic", False) else "false"
            self.bond_tree.insert("", "end", values=(bond.get("bond_id"), bond.get("atom_1"), bond.get("atom_2"), bond.get("order"), aromatic))
        for port in graph.get("connection_ports") or []:
            translation = ",".join(str(value) for value in port.get("cell_translation_working", [0, 0, 0]))
            self.port_tree.insert("", "end", values=(port.get("port_id"), port.get("atom_id"), port.get("connects_to_port"), port.get("bond_order"), translation))

    @staticmethod
    def _tree_values(tree: ttk.Treeview) -> list[tuple[str, ...]]:
        return [tuple(str(value) for value in tree.item(item, "values")) for item in tree.get_children()]

    def _collect(self) -> dict[str, Any]:
        basic = {key: entry.get().strip() for key, entry in self.basic_entries.items()}
        name = basic["polymer_name"]
        definition_id = basic["definition_id"] or _safe_id(name + "_v1", "polymer")
        atoms = []
        for atom_id, element, charge in self._tree_values(self.atom_tree):
            atoms.append({"atom_id": atom_id, "element": element, "formal_charge": int(charge)})
        bonds = []
        for bond_id, atom_1, atom_2, order, aromatic in self._tree_values(self.bond_tree):
            aromatic_value = aromatic.casefold() in {"true", "1", "yes", "y", "是"}
            bonds.append({"bond_id": bond_id, "atom_1": atom_1, "atom_2": atom_2, "order": float(order), "aromatic": aromatic_value})
        ports = []
        for port_id, atom_id, target, order, translation in self._tree_values(self.port_tree):
            vector = [int(item.strip()) for item in translation.replace("，", ",").split(",")]
            if len(vector) != 3:
                raise ValueError(f"端口 {port_id} 的晶胞平移必须是三个整数，例如 0,0,1。")
            ports.append({"port_id": port_id, "atom_id": atom_id, "connects_to_port": target, "bond_order": float(order), "cell_translation_working": vector})
        return {
            "schema_id": "urn:masters:schema:polymer-definition:1.0.0",
            "schema_version": "1.0.0",
            "definition_id": definition_id,
            "polymer_name": name,
            "aliases": [item.strip() for item in basic["aliases"].replace("，", ",").split(",") if item.strip()],
            "sequence_rule": basic["sequence_rule"],
            "regioregularity": basic["regioregularity"],
            "tacticity": basic["tacticity"],
            "target_conformation": basic["target_conformation"] or None,
            "repeat_graph": {
                "graph_id": _safe_id("repeat_graph_" + definition_id, "repeat_graph"),
                "formula": basic["formula"],
                "atoms": atoms,
                "bonds": bonds,
                "connection_ports": ports,
                "net_charge": sum(item["formal_charge"] for item in atoms),
                "origin": "human_supplied",
                "review_status": "unreviewed",
            },
            "source": {"kind": "MASTERS_graphical_editor", "citation": "", "note": "由用户在图形化编辑器中建立，仍需人工化学审核。"},
        }

    def _report(self) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        try:
            payload = self._collect()
            report = validate_polymer_definition(payload, self.schema_path)
        except (TypeError, ValueError) as exc:
            self.status_label.configure(text=f"输入错误：{exc}", fg=RED)
            messagebox.showerror("无法验证", str(exc), parent=self)
            return None, None
        if report["valid"]:
            summary = report["summary"]
            self.status_label.configure(text=f"✓ 机器检查通过：{summary['atom_count']} 原子 / {summary['bond_count']} 键 / {summary['port_count']} 端口", fg=GREEN)
        else:
            self.status_label.configure(text=f"发现 {len(report['errors'])} 个问题", fg=RED)
        return payload, report

    def _validate_only(self) -> None:
        payload, report = self._report()
        if payload is None or report is None:
            return
        if report["valid"]:
            messagebox.showinfo("机器检查通过", "结构关系完整。进入计算前仍需人工核对化学含义。", parent=self)
        else:
            messagebox.showerror("检查未通过", "\n".join(report["errors"][:10]), parent=self)

    def _validate_and_save(self) -> None:
        payload, report = self._report()
        if payload is None or report is None or not report["valid"]:
            if report and report["errors"]:
                messagebox.showerror("检查未通过", "\n".join(report["errors"][:10]), parent=self)
            return
        destination = filedialog.asksaveasfilename(
            parent=self,
            title="保存 MASTERS 重复单元定义",
            initialdir=str(self.initial_dir),
            initialfile=f"{payload['definition_id']}.json",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
        )
        if not destination:
            return
        path = Path(destination)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.on_saved(path, payload)
        self.destroy()
