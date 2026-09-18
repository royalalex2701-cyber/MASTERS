"""MASTERS 聚合物晶体结构解析桌面向导。"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable

from .gui_logic import build_case_view_model, build_navigation_state, import_standard_json, load_json
from .polymer_definition import register_polymer_definition, validate_polymer_definition, write_polyethylene_template
from .polymer_editor_gui import PolymerDefinitionEditor
from .search_planning import ALGORITHMS, build_search_plan, discover_search_plans, save_search_plan
from .energy_models import build_energy_model_assessment, save_energy_model_decision
from .compute_setup import (
    discover_cutoff_plans,
    discover_compute_setups,
    discover_upf_selections,
    generate_cutoff_convergence_inputs,
    inspect_upf_selections,
    probe_xtb_runtime,
    save_compute_setup,
    save_upf_selection,
)
from .cutoff_convergence import (
    DEFAULT_THRESHOLDS,
    analyze_cutoff_convergence,
    cutoff_task_from_manifest,
    preflight_cutoff_task,
    start_cutoff_task,
    write_cutoff_task_state,
)
from .kpoint_convergence import (
    analyze_kpoint_convergence,
    discover_kpoint_plans,
    generate_kpoint_convergence_inputs,
    kpoint_task_from_manifest,
    preflight_kpoint_task,
    start_kpoint_task,
    write_kpoint_task_state,
)
from .dft_baseline import discover_dft_baselines, freeze_dft_baseline
from .candidate_screening import discover_candidates, register_candidate, screen_candidates, update_candidate_metrics
from .chain_builder import generate_pe_reference_candidates
from .lammps_energy import (
    analyze_airebo_batch,
    discover_energy_batches,
    prepare_airebo_batch,
    probe_lammps_runtime,
    run_airebo_batch,
)
from .diffraction_scoring import available_reflection_datasets, discover_diffraction_batches, score_candidate_reflections
from .candidate_stages import (
    advance_candidate_stage,
    candidate_queue_progress,
    discover_candidate_stage_queues,
    next_candidate_queue_action,
    prepare_candidate_stage_queue,
    write_candidate_batch_state,
)
from .candidate_comparison import (
    build_candidate_stage_comparison,
    discover_candidate_comparisons,
    record_known_structure_choice,
    record_candidate_structure_choice,
)
from .task_control import analyze_qe_task, preflight_task, probe_qe_runtime, start_qe_task, task_from_manifest, write_task_state
from .workflow_control import (
    build_s0_step,
    confirm_assumptions_step,
    prepare_crystallography_step,
    prepare_dft_input_step,
)
from .ui_theme import (
    AMBER, AMBER_SOFT, BG, BLUE, BLUE_DARK, BLUE_HOVER, BLUE_SOFT, BORDER,
    BORDER_SUBTLE, CYAN, FONT_LATIN, FONT_MONO, FONT_UI, GREEN, GREEN_SOFT,
    INK, MUTED, NAV, NAV_HOVER, PAGE_PAD_X, PANEL, RED, RED_SOFT, SECTION_GAP,
    SURFACE, SURFACE_ELEVATED, SURFACE_HOVER, TEXT_DISABLED, TEXT_SECONDARY,
    status_style,
)


TERM_HELP = {
    "JSON Schema": "一份机器可检查的数据格式说明。它确认字段、数据类型和必填项是否符合约定，但不代表科学结论一定正确。",
    "重复单元": "沿聚合物链周期重复的最小化学片段。程序还需要知道该片段怎样与前后相邻单元连接。",
    "PBC": "周期性边界条件。晶胞在三维空间重复，跨越晶胞边界的聚合物键仍然属于同一条无限周期链。",
    "ASU": "不对称单元。它是利用空间群对称操作可以生成完整晶胞的最小独立原子集合。",
    "空间群": "描述晶体平移、旋转、镜面、滑移面和螺旋轴等对称规律的标准分类。",
    "P1": "只保留晶格平移、不施加额外空间群对称操作的表示。完整晶胞原子可以在 P1 中显式列出。",
    "S0": "实验结构基线：尽量保持文献晶胞与坐标，用于确认数据转写、结构因子和实验衍射能否复现。",
    "采样": "在允许变化的结构变量范围内提出一批候选结构，例如改变链的方位、位置、构象或晶胞参数。",
    "硬约束": "候选生成和优化过程中必须始终满足的条件，例如化学连接、链周期或已知晶胞限制。",
    "Pareto": "当能量和衍射匹配不能用固定权重合成时，保留在任一指标上都没有被其他候选全面超过的结构。",
    "DFT": "密度泛函理论。这里由 Quantum ESPRESSO 计算能量、原子受力和结构优化结果。",
    "S1": "固定实验晶胞，只优化晶胞内原子坐标，用于得到靠近实验条件的 DFT 结构。",
    "S2a": "固定聚合物链周期，放松横向晶胞和原子坐标，用于观察链间堆积的响应。",
    "S2b": "在设定的对称/晶胞约束下进一步放松晶胞长度和原子坐标，用于零压结构。",
    "截断能": "平面波基组允许包含的最高动能。数值越高通常越精确也越耗时，必须做收敛测试。",
    "k 点": "布里渊区的电子结构采样点。网格加密后结果不再明显变化，才说明 k 点设置收敛。",
    "Fcalc": "根据候选原子种类、坐标、占位率和位移参数计算得到的结构因子振幅。",
    "R1": "Fcalc 与实验 Fobs 的差异指标之一。在同一数据集和计算规则下，通常越低表示衍射匹配越好。",
    "ΔR1": "某优化阶段的 R1 相对 S0 的变化。正值表示衍射匹配变差，负值表示改善。",
}


class ScrollFrame(tk.Frame):
    def __init__(self, parent: tk.Widget, **kwargs: Any) -> None:
        super().__init__(parent, **kwargs)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.body = tk.Frame(self.canvas, bg=BG)
        self.window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.bind_all("<MouseWheel>", self._wheel)

    def _wheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120), "units")


class MastersApp(tk.Tk):
    def __init__(self, project_root: str | Path | None = None) -> None:
        super().__init__()
        self.project_root = Path(project_root or Path(__file__).resolve().parents[2]).resolve()
        self.schema_path = self.project_root / "schemas" / "polycryst_case_input_v1.schema.json"
        self.polymer_schema_path = self.project_root / "schemas" / "masters_polymer_definition_v1.schema.json"
        self.polymer_registry = self.project_root / "output" / "MASTERS_重复单元定义库"
        self.view_model: dict[str, Any] | None = None
        self.current_page = "首页"
        self.loaded_polymer_definition: dict[str, Any] | None = None
        self.loaded_polymer_definition_path: str | None = None
        self.runtime_result: dict[str, Any] | None = None
        self.xtb_runtime_result: dict[str, Any] | None = None
        self.pending_upf_review: dict[str, Any] | None = None
        self.upf_ui_case_id: str | None = None
        self.upf_current_setup_path: str | None = None
        self.upf_choice_vars: dict[str, tk.StringVar] = {}
        self.upf_confirm_vars: dict[str, tk.BooleanVar] = {}
        self.upf_metadata_labels: dict[str, tk.Label] = {}
        self.upf_confirm_widgets: dict[str, tk.Checkbutton] = {}
        self.upf_consistency_label: tk.Label | None = None
        self.running_process: subprocess.Popen[str] | None = None
        self.running_task: dict[str, Any] | None = None
        self.running_energy_batch = False
        self.candidate_batch_active = False
        self.candidate_batch_stop_requested = False
        self.candidate_batch_queue_path: str | None = None
        self.task_events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.task_console: tk.Text | None = None
        self.loaded_source_path: str | None = None
        self.title("MASTERS · 聚合物晶体结构解析与模拟")
        self.geometry("1320x860")
        self.minsize(1100, 720)
        self.configure(bg=BG)
        self._configure_styles()
        self._build_shell()
        self._bind_shortcuts()
        self.bind("<Configure>", self._on_window_resize, add="+")

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", font=(FONT_UI, 10), rowheight=32, background=PANEL, fieldbackground=PANEL, foreground=INK, bordercolor=BORDER_SUBTLE, relief="flat")
        style.configure("Treeview.Heading", font=(FONT_UI, 10, "bold"), background=SURFACE_ELEVATED, foreground=TEXT_SECONDARY, relief="flat", borderwidth=0)
        style.map("Treeview", background=[("selected", BLUE_SOFT)], foreground=[("selected", INK)])
        style.configure("TScrollbar", background=SURFACE_ELEVATED, troughcolor=BG, bordercolor=BG, arrowcolor=MUTED, relief="flat")
        style.map("TScrollbar", background=[("active", SURFACE_HOVER)])
        style.configure("TCombobox", fieldbackground=SURFACE, background=SURFACE_ELEVATED, foreground=INK, arrowcolor=MUTED, bordercolor=BORDER, padding=5)
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", SURFACE), ("focus", SURFACE_ELEVATED)],
            foreground=[("disabled", TEXT_DISABLED), ("readonly", INK)],
            bordercolor=[("focus", BLUE)],
        )
        style.configure("TProgressbar", background=BLUE, troughcolor=SURFACE, bordercolor=SURFACE, lightcolor=BLUE, darkcolor=BLUE)

    def _build_shell(self) -> None:
        header = tk.Frame(self, bg=PANEL, height=76, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        header.pack(side="top", fill="x")
        header.pack_propagate(False)
        logo = tk.Label(header, text="M", font=(FONT_LATIN, 14, "bold"), fg="white", bg=BLUE_DARK, padx=12, pady=7)
        logo.pack(side="left", padx=(24, 11), pady=17)
        brand = tk.Frame(header, bg=PANEL)
        brand.pack(side="left", pady=13)
        tk.Label(brand, text="MASTERS", font=(FONT_LATIN, 17, "bold"), fg=INK, bg=PANEL).pack(anchor="w")
        tk.Label(brand, text="LOCAL · TRACEABLE · REPRODUCIBLE", font=(FONT_LATIN, 7, "bold"), fg=MUTED, bg=PANEL).pack(anchor="w", pady=(1, 0))

        header_context = tk.Frame(header, bg=PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        header_context.pack(side="left", fill="y", padx=(28, 8), pady=12)
        self.header_case_title = tk.Label(
            header_context, text="尚未载入结构", font=(FONT_UI, 9, "bold"), fg=TEXT_SECONDARY,
            bg=PANEL, anchor="w",
        )
        self.header_case_title.pack(anchor="w", padx=13, pady=(7, 0))
        self.header_case_source = tk.Label(
            header_context, text="请打开标准 JSON", font=(FONT_UI, 8), fg=MUTED, bg=PANEL, anchor="w",
        )
        self.header_case_source.pack(anchor="w", padx=13, pady=(1, 7))
        self._tech_button(header, "打开 JSON", self.choose_case, role="secondary").pack(side="right", padx=24, pady=18)
        tk.Frame(self, bg=BORDER_SUBTLE, height=1).pack(side="top", fill="x")

        footer = tk.Frame(self, bg=NAV, height=32, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        footer.pack(side="bottom", fill="x")
        footer.pack_propagate(False)
        tk.Label(footer, text="MASTERS  ·  LOCAL SCIENTIFIC WORKSPACE", font=(FONT_LATIN, 8, "bold"), fg=MUTED, bg=NAV).pack(side="left", padx=18)
        self.footer_progress = tk.Label(footer, text="等待载入任务", font=(FONT_UI, 8), fg=MUTED, bg=NAV)
        self.footer_progress.pack(side="right", padx=18)
        self.footer_activity = tk.Label(footer, text="○  就绪", font=(FONT_UI, 8, "bold"), fg=MUTED, bg=NAV)
        self.footer_activity.pack(side="right", padx=(8, 4))
        self.footer_task_progress = ttk.Progressbar(footer, mode="indeterminate", length=90)

        main = tk.Frame(self, bg=BG)
        main.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(main, bg=NAV, width=286, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.content = tk.Frame(main, bg=BG)
        self.content.pack(side="left", fill="both", expand=True)

        tk.Label(self.sidebar, text="任务导航", font=(FONT_UI, 11, "bold"), fg=INK, bg=NAV).pack(anchor="w", padx=22, pady=(20, 3))
        tk.Label(self.sidebar, text="WORKFLOW NAVIGATION", font=(FONT_LATIN, 7, "bold"), fg=MUTED, bg=NAV).pack(anchor="w", padx=22, pady=(0, 12))
        self.nav_buttons: dict[str, tk.Button] = {}
        self.nav_frames: dict[str, tk.Frame] = {}
        self.nav_markers: dict[str, tk.Label] = {}
        self.nav_notes: dict[str, str] = {}
        self._create_nav_item(self.sidebar, "首页", "任务概览与下一步", icon="⌂")
        tk.Label(self.sidebar, text="工作流", font=(FONT_UI, 8, "bold"), fg=MUTED, bg=NAV).pack(anchor="w", padx=22, pady=(12, 5))
        for name, note in (
            ("数据导入", "检查 JSON 与处理路线"),
            ("分子定义", "重复单元与周期连接"),
            ("晶体学处理", "对称展开与实验结构"),
            ("候选搜索", "坐标不足时建立候选"),
            ("结构优化", "实验结构、原子与晶胞优化"),
            ("结果评估", "按用途选择最终结构"),
        ):
            self._create_nav_item(self.sidebar, name, note)
        tk.Label(self.sidebar, text="文件与记录", font=(FONT_UI, 8, "bold"), fg=MUTED, bg=NAV).pack(anchor="w", padx=22, pady=(12, 5))
        self._create_nav_item(self.sidebar, "文件管理", "来源、运行记录与输出", icon="□")

        system_line = tk.Label(
            self.sidebar, text="●  本地数据    ●  记录可追踪", font=(FONT_UI, 8, "bold"),
            fg=GREEN, bg=NAV,
        )
        system_line.pack(side="bottom", anchor="w", padx=21, pady=(0, 13))
        self.case_sidebar_card = tk.Frame(self.sidebar, bg=PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        self.case_sidebar_card.pack(side="bottom", fill="x", padx=12, pady=(10, 10))
        tk.Label(self.case_sidebar_card, text="当前结构", font=(FONT_UI, 8, "bold"), fg=MUTED, bg=PANEL).pack(anchor="w", padx=12, pady=(11, 3))
        self.case_title_label = tk.Label(
            self.case_sidebar_card, text="尚未载入", wraplength=230, justify="left",
            font=(FONT_UI, 10, "bold"), fg=INK, bg=PANEL,
        )
        self.case_title_label.pack(anchor="w", padx=12)
        self.case_source_label = tk.Label(
            self.case_sidebar_card, text="打开标准 JSON 后显示", wraplength=230, justify="left",
            font=(FONT_UI, 8), fg=TEXT_SECONDARY, bg=PANEL,
        )
        self.case_source_label.pack(anchor="w", padx=12, pady=(2, 6))
        self.case_id_label = tk.Label(
            self.case_sidebar_card, text="Case ID：—", wraplength=230, justify="left",
            font=(FONT_MONO, 7), fg=MUTED, bg=PANEL,
        )
        self.case_id_label.pack(anchor="w", padx=12)
        self.copy_case_button = self._tech_button(self.case_sidebar_card, "复制 Case ID", self._copy_case_id, role="tertiary")
        self.copy_case_button.pack(anchor="w", padx=12, pady=(8, 11))
        self.show_page("首页")

    def _create_nav_item(self, parent: tk.Widget, name: str, note: str, *, icon: str = "○") -> None:
        frame = tk.Frame(parent, bg=NAV)
        frame.pack(fill="x", padx=9, pady=1)
        marker = tk.Label(frame, text=icon, width=3, font=(FONT_UI, 10, "bold"), fg=MUTED, bg=NAV)
        marker.pack(side="left", fill="y", padx=(5, 0))
        button = tk.Button(
            frame, text=f"{name}\n{note}", anchor="w", justify="left",
            command=lambda n=name: self.show_page(n), font=(FONT_UI, 9),
            fg=TEXT_SECONDARY, bg=NAV, activebackground=NAV_HOVER, activeforeground=INK,
            relief="flat", borderwidth=0, padx=8, pady=7, cursor="hand2", takefocus=True,
        )
        button.pack(side="left", fill="x", expand=True)
        button.bind("<FocusIn>", lambda _event, widget=button: widget.configure(highlightbackground=BLUE, highlightthickness=1))
        button.bind("<FocusOut>", lambda _event, widget=button: widget.configure(highlightthickness=0))
        self.nav_frames[name] = frame
        self.nav_markers[name] = marker
        self.nav_buttons[name] = button
        self.nav_notes[name] = note

    def _copy_case_id(self) -> None:
        if not self.view_model:
            return
        self.clipboard_clear()
        self.clipboard_append(str(self.view_model["case_id"]))
        self.copy_case_button.configure(text="已复制")
        self.after(1400, lambda: self.copy_case_button.winfo_exists() and self.copy_case_button.configure(text="复制 Case ID"))

    def _refresh_navigation(self) -> None:
        navigation = build_navigation_state(self.view_model)
        page_states = navigation["pages"]
        for page, button in self.nav_buttons.items():
            active = page == self.current_page
            background = SURFACE_ELEVATED if active else NAV
            self.nav_frames[page].configure(bg=background)
            button.configure(bg=background, fg=INK if active else TEXT_SECONDARY)
            marker = self.nav_markers[page]
            marker.configure(bg=background)
            if page in page_states:
                page_state = page_states[page]
                visual = status_style(page_state["status"])
                marker.configure(text=visual["icon"], fg=visual["fg"])
                button.configure(text=f"{page}\n{page_state['label']}")
            else:
                marker.configure(text="⌂" if page == "首页" else "□", fg=BLUE if active else MUTED)
                button.configure(text=f"{page}\n{self.nav_notes[page]}")
        current = navigation["current_page"]
        self.footer_progress.configure(text=f"建议下一步：{current}")

    def choose_case(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择上游标准文献 JSON 或 case-input JSON",
            initialdir=str(self.project_root),
            filetypes=[("标准 JSON", "*.json"), ("所有文件", "*.*")],
        )
        if selected:
            self.load_case(selected)

    def load_case(self, path: str | Path, *, target_page: str = "数据导入") -> None:
        self._set_activity("running", "正在载入结构任务")
        previous_case_id = self.view_model.get("case_id") if self.view_model else None
        try:
            imported = import_standard_json(
                path,
                self.schema_path,
                self.project_root / "output" / "gui_imports",
                polymer_registry_root=self.polymer_registry,
                polymer_definition_schema=self.polymer_schema_path,
                polymer_definition=self.loaded_polymer_definition,
                polymer_definition_path=self.loaded_polymer_definition_path,
            )
            self.view_model = build_case_view_model(
                imported["case_path"],
                self.schema_path,
                search_root=self.project_root / "output",
            )
            self.view_model["selected_source_path"] = str(Path(path).resolve())
            self.view_model["selected_source_kind"] = imported["source_kind"]
            self.view_model["derived_case_created"] = imported["created"]
        except Exception as exc:  # GUI 边界：将解析错误转成用户可读消息
            self._set_activity("failed", "任务载入失败")
            messagebox.showerror("无法载入", str(exc), parent=self)
            return
        if previous_case_id != self.view_model.get("case_id"):
            self.pending_upf_review = None
            self.upf_ui_case_id = str(self.view_model.get("case_id"))
        self.loaded_source_path = str(Path(path).resolve())
        display = self.view_model["display"]
        self.case_title_label.configure(text=display["title"])
        self.case_source_label.configure(text=display["source_label"])
        self.case_id_label.configure(text="Case ID：\n" + str(self.view_model["case_id"]))
        self.header_case_title.configure(text=display["title"])
        self.header_case_source.configure(text=f"{display['source_label']}  ·  {self.view_model['route_label']}")
        self._set_activity("complete", "任务已载入")
        self.show_page(target_page)

    def show_page(self, name: str) -> None:
        self.current_page = name
        self._refresh_navigation()
        for child in self.content.winfo_children():
            child.destroy()
        frame = ScrollFrame(self.content, bg=BG)
        frame.pack(fill="both", expand=True)
        renderer: dict[str, Callable[[tk.Frame], None]] = {
            "首页": self._page_home,
            "数据导入": self._page_import,
            "分子定义": self._page_polymer,
            "晶体学处理": self._page_crystallography,
            "候选搜索": self._page_search,
            "结构优化": self._page_stages,
            "结果评估": self._page_comparison,
            "文件管理": self._page_files,
        }
        renderer[name](frame.body)

    def _title(self, parent: tk.Widget, title: str, subtitle: str) -> None:
        block = tk.Frame(parent, bg=BG)
        block.pack(fill="x", padx=PAGE_PAD_X, pady=(25, 15))
        tk.Label(block, text="工作流  /  " + title, font=(FONT_LATIN, 8, "bold"), fg=MUTED, bg=BG).pack(anchor="w", pady=(0, 6))
        tk.Label(block, text=title, font=(FONT_UI, 20, "bold"), fg=INK, bg=BG).pack(anchor="w")
        tk.Label(block, text=subtitle, font=(FONT_UI, 10), fg=TEXT_SECONDARY, bg=BG, wraplength=900, justify="left").pack(anchor="w", pady=(5, 0))

    def _card(self, parent: tk.Widget, title: str, value: str, note: str = "", tone: str = "blue") -> tk.Frame:
        colors = {"blue": BLUE, "green": GREEN, "amber": AMBER, "red": RED}
        color = colors[tone]
        card = tk.Frame(parent, bg=SURFACE_ELEVATED, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        tk.Frame(card, bg=color, width=3).pack(side="left", fill="y")
        body = tk.Frame(card, bg=SURFACE_ELEVATED)
        body.pack(side="left", fill="both", expand=True, padx=15, pady=14)
        tk.Label(body, text=title, font=(FONT_UI, 8, "bold"), fg=MUTED, bg=SURFACE_ELEVATED).pack(anchor="w")
        tk.Label(body, text=value, font=(FONT_UI, 13, "bold"), fg=INK, bg=SURFACE_ELEVATED).pack(anchor="w", pady=(5, 0))
        if note:
            tk.Label(body, text=note, font=(FONT_UI, 8), fg=MUTED, bg=SURFACE_ELEVATED, wraplength=240, justify="left").pack(anchor="w", pady=(5, 0))
        return card

    def _section(self, parent: tk.Widget, title: str, subtitle: str = "") -> tk.Frame:
        outer = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        outer.pack(fill="x", padx=PAGE_PAD_X, pady=SECTION_GAP)
        head = tk.Frame(outer, bg=PANEL)
        head.pack(fill="x", padx=20, pady=(17, 8))
        tk.Label(head, text=title, font=(FONT_UI, 12, "bold"), fg=INK, bg=PANEL).pack(anchor="w")
        if subtitle:
            tk.Label(head, text=subtitle, font=(FONT_UI, 9), fg=MUTED, bg=PANEL, wraplength=870, justify="left").pack(anchor="w", pady=(4, 0))
        body = tk.Frame(outer, bg=PANEL)
        body.pack(fill="x", padx=20, pady=(0, 18))
        return body

    def _collapsible_section(
        self, parent: tk.Widget, title: str, subtitle: str = "", *, expanded: bool = False,
    ) -> tk.Frame:
        """建立可按需展开的辅助内容区；返回的 body 与普通 section 用法一致。"""

        outer = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        outer.pack(fill="x", padx=PAGE_PAD_X, pady=SECTION_GAP)
        header = tk.Frame(outer, bg=PANEL)
        header.pack(fill="x", padx=14, pady=8)
        body = tk.Frame(outer, bg=PANEL)
        state = {"expanded": expanded}
        arrow = tk.StringVar(value="▾" if expanded else "▸")
        disclosure = tk.StringVar(value="收起" if expanded else "展开")

        def toggle() -> None:
            state["expanded"] = not state["expanded"]
            arrow.set("▾" if state["expanded"] else "▸")
            disclosure.set("收起" if state["expanded"] else "展开")
            if state["expanded"]:
                body.pack(fill="x", padx=20, pady=(0, 18))
            else:
                body.pack_forget()

        toggle_button = tk.Button(
            header, textvariable=arrow, command=toggle, font=(FONT_UI, 12, "bold"),
            fg=BLUE, bg=PANEL, activebackground=SURFACE_HOVER, activeforeground=INK,
            relief="flat", borderwidth=0, width=3, cursor="hand2", takefocus=True,
        )
        toggle_button.pack(side="left", padx=(0, 4))
        labels = tk.Frame(header, bg=PANEL)
        labels.pack(side="left", fill="x", expand=True)
        title_button = tk.Button(
            labels, text=title, command=toggle, anchor="w", font=(FONT_UI, 11, "bold"),
            fg=INK, bg=PANEL, activebackground=PANEL, activeforeground=INK,
            relief="flat", borderwidth=0, cursor="hand2", takefocus=True,
        )
        title_button.pack(fill="x")
        if subtitle:
            tk.Label(labels, text=subtitle, font=(FONT_UI, 8), fg=MUTED, bg=PANEL, wraplength=850, justify="left").pack(anchor="w", padx=5, pady=(2, 0))
        tk.Label(header, textvariable=disclosure, font=(FONT_UI, 8), fg=MUTED, bg=PANEL).pack(side="right", padx=8)
        if expanded:
            body.pack(fill="x", padx=20, pady=(0, 18))
        return body

    def _terminology_help(self, parent: tk.Widget, terms: tuple[str, ...]) -> None:
        """在页面顶部提供一致的、非侵入式术语解释入口。"""

        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", padx=PAGE_PAD_X, pady=(0, 3))
        tk.Label(row, text="术语帮助", font=(FONT_UI, 8, "bold"), fg=MUTED, bg=BG).pack(side="left", padx=(0, 7))
        for term in terms:
            button = tk.Button(
                row, text=f"?  {term}", command=lambda value=term: self._show_term_help(value),
                font=(FONT_UI, 8), fg=TEXT_SECONDARY, bg=SURFACE, activebackground=SURFACE_HOVER,
                activeforeground=INK, relief="flat", borderwidth=0, padx=9, pady=4,
                cursor="hand2", takefocus=True, highlightbackground=BORDER_SUBTLE, highlightthickness=1,
            )
            button.pack(side="left", padx=3)
            button.bind("<FocusIn>", lambda _event, widget=button: widget.configure(highlightbackground=BLUE))
            button.bind("<FocusOut>", lambda _event, widget=button: widget.configure(highlightbackground=BORDER_SUBTLE))

    def _show_term_help(self, term: str) -> None:
        messagebox.showinfo(f"术语帮助 · {term}", TERM_HELP.get(term, "暂时没有该术语的说明。"), parent=self)

    def _bind_shortcuts(self) -> None:
        self.bind_all("<Control-o>", lambda _event: self.choose_case(), add="+")
        for index, page in enumerate(("数据导入", "分子定义", "晶体学处理", "候选搜索", "结构优化", "结果评估"), start=1):
            self.bind_all(f"<Control-Key-{index}>", lambda _event, target=page: self.show_page(target), add="+")
        self.bind_all("<F1>", lambda _event: self._show_term_help("ASU"), add="+")

    def _on_window_resize(self, event: tk.Event) -> None:
        if event.widget is not self or not hasattr(self, "sidebar"):
            return
        target_width = 244 if event.width < 1250 else 286
        if int(self.sidebar.cget("width")) != target_width:
            self.sidebar.configure(width=target_width)

    def _set_activity(self, status: str, message: str) -> None:
        if not hasattr(self, "footer_activity"):
            return
        visual = status_style(status)
        self.footer_activity.configure(text=f"{visual['icon']}  {message}", fg=visual["fg"])
        if status in {"running", "ready"} and status == "running":
            if not self.footer_task_progress.winfo_manager():
                self.footer_task_progress.pack(side="right", padx=4, pady=8)
            self.footer_task_progress.start(12)
        else:
            self.footer_task_progress.stop()
            self.footer_task_progress.pack_forget()

    def _function_strip(self, parent: tk.Widget, input_text: str, action_text: str, output_text: str) -> None:
        """用固定的输入—处理—输出说明消除页面用途歧义。"""

        strip = tk.Frame(parent, bg=BG)
        strip.pack(fill="x", padx=PAGE_PAD_X - 7, pady=(0, 8))
        for index, (label, value, color) in enumerate(
            (("INPUT  输入", input_text, BLUE), ("PROCESS  本页操作", action_text, CYAN), ("OUTPUT  输出", output_text, GREEN))
        ):
            cell = tk.Frame(strip, bg=SURFACE, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
            cell.grid(row=0, column=index, sticky="nsew", padx=6)
            strip.grid_columnconfigure(index, weight=1)
            tk.Label(cell, text=label, font=(FONT_LATIN, 8, "bold"), fg=color, bg=SURFACE).pack(anchor="w", padx=14, pady=(11, 3))
            tk.Label(cell, text=value, font=(FONT_UI, 9), fg=TEXT_SECONDARY, bg=SURFACE, wraplength=260, justify="left").pack(anchor="w", padx=14, pady=(0, 12))

    def _workflow_page_intro(
        self,
        parent: tk.Widget,
        page: str,
        title: str,
        subtitle: str,
        input_text: str,
        validation_text: str,
        output_text: str,
    ) -> None:
        """工作流页面的统一入口，只显示已有状态，不产生科学判定。"""

        order = ("数据导入", "分子定义", "晶体学处理", "候选搜索", "结构优化", "结果评估")
        next_pages = {
            "数据导入": "分子定义",
            "分子定义": "晶体学处理",
            "晶体学处理": "候选搜索或结构优化（由路线决定）",
            "候选搜索": "结构优化",
            "结构优化": "结果评估",
            "结果评估": "记录用途结构并归档",
        }
        navigation = build_navigation_state(self.view_model)
        state = navigation["pages"][page]
        visual = status_style(state["status"])
        position = order.index(page) + 1

        self._title(parent, title, subtitle)
        overview = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        overview.pack(fill="x", padx=PAGE_PAD_X, pady=(0, SECTION_GAP))

        status_block = tk.Frame(overview, bg=PANEL, width=185)
        status_block.grid(row=0, column=0, sticky="nsew", padx=(18, 10), pady=16)
        tk.Label(status_block, text=f"STEP {position:02d} / {len(order):02d}", font=(FONT_LATIN, 8, "bold"), fg=BLUE, bg=PANEL).pack(anchor="w")
        tk.Label(status_block, text=page, font=(FONT_UI, 13, "bold"), fg=INK, bg=PANEL).pack(anchor="w", pady=(5, 7))
        self._status_badge(status_block, state["status"], state["label"]).pack(anchor="w")

        for column, (label, value, color) in enumerate(
            (
                ("INPUT  输入", input_text, BLUE),
                ("VALIDATION  验证", validation_text, AMBER),
                ("OUTPUT  输出", output_text, GREEN),
            ),
            start=1,
        ):
            cell = tk.Frame(overview, bg=SURFACE, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
            cell.grid(row=0, column=column, sticky="nsew", padx=5, pady=12)
            overview.grid_columnconfigure(column, weight=1)
            tk.Label(cell, text=label, font=(FONT_LATIN, 8, "bold"), fg=color, bg=SURFACE).pack(anchor="w", padx=13, pady=(11, 4))
            tk.Label(cell, text=value, font=(FONT_UI, 8), fg=TEXT_SECONDARY, bg=SURFACE, wraplength=220, justify="left").pack(anchor="w", padx=13, pady=(0, 11))
        overview.grid_columnconfigure(0, weight=0)

        next_bar = tk.Frame(overview, bg=SURFACE_ELEVATED)
        next_bar.grid(row=1, column=0, columnspan=4, sticky="ew", padx=18, pady=(0, 14))
        tk.Label(next_bar, text="NEXT  下一步", font=(FONT_LATIN, 8, "bold"), fg=CYAN, bg=SURFACE_ELEVATED).pack(side="left", padx=(13, 9), pady=9)
        next_text = (
            f"当前建议停留在本页：{state['label']}。完成页面中的主要操作后进入 {next_pages[page]}。"
            if navigation["current_page"] == page
            else f"本页状态：{state['label']}。后续阶段：{next_pages[page]}。"
        )
        tk.Label(next_bar, text=next_text, font=(FONT_UI, 8), fg=TEXT_SECONDARY, bg=SURFACE_ELEVATED, wraplength=760, justify="left").pack(side="left", fill="x", expand=True, pady=9)

    def _unavailable_action(self, parent: tk.Widget, action: str, reason: str) -> tk.Frame:
        """用统一样式说明某项操作当前不可用及其原因。"""

        row = tk.Frame(parent, bg=AMBER_SOFT, highlightbackground=AMBER, highlightthickness=1)
        tk.Label(row, text=f"暂不可用 · {action}", font=(FONT_UI, 9, "bold"), fg=AMBER, bg=AMBER_SOFT).pack(side="left", padx=12, pady=9)
        tk.Label(row, text=reason, font=(FONT_UI, 8), fg=TEXT_SECONDARY, bg=AMBER_SOFT, wraplength=680, justify="left").pack(side="left", fill="x", expand=True, padx=(0, 12), pady=9)
        return row

    def _page_home(self, parent: tk.Widget) -> None:
        self._title(parent, "聚合物晶体结构工作台", "导入任意标准案例后，系统会根据数据完整度、处理路线和计算记录给出当前状态与下一步。")
        vm = self.view_model
        navigation = build_navigation_state(vm)

        task = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        task.pack(fill="x", padx=PAGE_PAD_X, pady=(0, SECTION_GAP))
        task_main = tk.Frame(task, bg=PANEL)
        task_main.pack(side="left", fill="both", expand=True, padx=22, pady=19)
        tk.Label(task_main, text="CURRENT TASK  当前任务", font=(FONT_LATIN, 8, "bold"), fg=BLUE, bg=PANEL).pack(anchor="w")
        if vm:
            display = vm.get("display") or {}
            tk.Label(task_main, text=display.get("title", "未命名结构任务"), font=(FONT_UI, 17, "bold"), fg=INK, bg=PANEL).pack(anchor="w", pady=(6, 2))
            tk.Label(
                task_main,
                text=f"{display.get('source_label', '来源未命名')}  ·  {vm.get('route_label', '路线待判定')}",
                font=(FONT_UI, 9), fg=TEXT_SECONDARY, bg=PANEL,
            ).pack(anchor="w")
            tk.Label(task_main, text=f"Case ID  {vm.get('case_id', '—')}", font=(FONT_MONO, 8), fg=MUTED, bg=PANEL).pack(anchor="w", pady=(8, 0))
            controls = tk.Frame(task, bg=PANEL)
            controls.pack(side="right", padx=22, pady=18)
            self._status_badge(controls, "ready", f"下一步：{navigation['current_page']}").pack(anchor="e", pady=(0, 10))
            self._tech_button(controls, f"继续到 {navigation['current_page']}  →", lambda: self.show_page(self._next_work_page()), primary=True).pack(anchor="e")
        else:
            tk.Label(task_main, text="尚未载入结构任务", font=(FONT_UI, 17, "bold"), fg=INK, bg=PANEL).pack(anchor="w", pady=(6, 2))
            tk.Label(task_main, text="从上游已经整理好的标准 JSON 开始。导入后，当前任务和流程状态会在这里自动生成。", font=(FONT_UI, 9), fg=TEXT_SECONDARY, bg=PANEL).pack(anchor="w")
            controls = tk.Frame(task, bg=PANEL)
            controls.pack(side="right", padx=22, pady=18)
            self._tech_button(controls, "导入标准 JSON  →", self.choose_case, primary=True).pack(anchor="e")

        facts = tk.Frame(parent, bg=BG)
        facts.pack(fill="x", padx=PAGE_PAD_X - 7)
        if vm:
            chemistry = vm.get("chemistry_summary") or {}
            cell = vm.get("cell") or {}
            cell_text = " × ".join(str(cell.get(key, "—")) for key in ("a_angstrom", "b_angstrom", "c_angstrom"))
            completed = sum(1 for item in vm.get("stages", []) if str(item.get("status", "")).startswith("complete"))
            fact_items = [
                ("重复单元", str(chemistry.get("repeat_formula") or "未提供"), f"{chemistry.get('repeat_atom_count', 0)} 个原子", "blue"),
                ("晶体学输入", str(vm.get("symmetry", {}).get("standard_symbol") or "待补全"), f"a × b × c = {cell_text} Å", "blue"),
                ("坐标状态", str(vm.get("coordinate", {}).get("scope") or "未知"), f"来源原子 {vm.get('coordinate', {}).get('source_atom_count', 0)} 个", "amber"),
                ("优化进度", f"{completed} / 4", "S0、S1、S2a、S2b", "green" if completed == 4 else "blue"),
            ]
        else:
            fact_items = [
                ("输入", "标准 JSON", "不预设具体聚合物", "blue"),
                ("路线", "自动判定", "由坐标与实验信息决定", "blue"),
                ("搜索", "按需启用", "坐标不足时建立候选", "amber"),
                ("输出", "可追溯结构", "记录来源、假设与计算", "green"),
            ]
        for column, item in enumerate(fact_items):
            self._card(facts, *item).grid(row=0, column=column, sticky="nsew", padx=7, pady=4)
            facts.grid_columnconfigure(column, weight=1)

        flow = self._section(parent, "Workflow Stepper  分阶段向导", "每个节点显示当前任务的真实状态；点击节点可以查看输入、处理和输出。候选搜索是条件分支，不是每个任务都必须执行。")
        track = tk.Frame(flow, bg=PANEL)
        track.pack(fill="x", pady=(7, 2))
        steps = (
            ("01", "数据导入", "标准 JSON"),
            ("02", "分子定义", "重复单元与连接"),
            ("03", "晶体学处理", "对称、坐标与 S0"),
            ("04", "候选搜索", "仅在路线需要时"),
            ("05", "结构优化", "S1 与 S2"),
            ("06", "结果评估", "用途结构选择"),
        )
        for column, (number, page, note) in enumerate(steps):
            state = navigation["pages"][page]
            visual = status_style(state["status"])
            node = tk.Button(
                track, text=f"{number}  {visual['icon']}\n{page}\n{state['label']}\n{note}",
                command=lambda p=page: self.show_page(p), bg=SURFACE, activebackground=SURFACE_HOVER,
                fg=INK, activeforeground=INK, font=(FONT_UI, 8), justify="left", anchor="w",
                relief="flat", borderwidth=0, highlightbackground=visual["fg"], highlightthickness=1,
                padx=11, pady=10, cursor="hand2", takefocus=True,
            )
            node.grid(row=0, column=column, sticky="nsew", padx=5)
            track.grid_columnconfigure(column, weight=1)

        status_body = self._section(parent, "输入与计算状态", "这里汇总是否具备继续计算所需的基础条件；详情仍在各工作流页面中查看。")
        status_grid = tk.Frame(status_body, bg=PANEL)
        status_grid.pack(fill="x")
        if vm:
            schema_status = "complete" if vm.get("schema_valid") else "failed"
            symmetry = vm.get("symmetry") or {}
            symmetry_ready = symmetry.get("standard_symbol") not in {None, "", "待补全", "未提供"}
            stage_statuses = [str(item.get("status", "not_started")) for item in vm.get("stages", [])]
            dft_status = "complete" if stage_statuses and all(item.startswith("complete") for item in stage_statuses) else ("running" if any(item.startswith("running") for item in stage_statuses) else "ready")
            diffraction_count = sum(int(item.get("count") or 0) for item in vm.get("diffraction", []))
            status_items = [
                ("JSON Schema", schema_status, "格式通过" if schema_status == "complete" else "需要修正输入"),
                ("空间群与对称", "complete" if symmetry_ready else "needs_review", symmetry.get("standard_symbol") or "待补全"),
                ("DFT 阶段", dft_status, f"{sum(item.startswith('complete') for item in stage_statuses)} / 4 已完成"),
                ("实验衍射", "complete" if diffraction_count else "not_started", f"{diffraction_count} 条可计算数据" if diffraction_count else "本任务未提供"),
            ]
        else:
            status_items = [("JSON Schema", "ready", "等待导入"), ("空间群与对称", "not_started", "—"), ("DFT 阶段", "not_started", "—"), ("实验衍射", "not_started", "—")]
        for column, (title, state, note) in enumerate(status_items):
            cell = tk.Frame(status_grid, bg=SURFACE, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
            cell.grid(row=0, column=column, sticky="nsew", padx=5)
            status_grid.grid_columnconfigure(column, weight=1)
            tk.Label(cell, text=title, font=(FONT_UI, 9, "bold"), fg=INK, bg=SURFACE).pack(anchor="w", padx=13, pady=(12, 7))
            self._status_badge(cell, state).pack(anchor="w", padx=13)
            tk.Label(cell, text=note, font=(FONT_UI, 8), fg=MUTED, bg=SURFACE).pack(anchor="w", padx=13, pady=(7, 12))

        references = self._section(parent, "方法框架", "当前通用工作流综合两类方法：实验数据与分子模型协同建模，以及衍射辅助的候选结构搜索。")
        reference_items = [
            (
                "Yao et al., SmartMat (2021)",
                "Building crystal structures of conjugated polymers through X-ray diffraction and molecular modeling",
                "提供“实验晶胞/衍射约束 + 化学合理链模型 + 分阶段结构修正”的人工建模思路。",
            ),
            (
                "Powder X-ray diffraction assisted evolutionary algorithm",
                "Powder X-ray diffraction assisted evolutionary algorithm for crystal structure prediction",
                "提供“能量评价 + PXRD 匹配共同指导候选搜索”的自动搜索思路。",
            ),
        ]
        for index, (citation, title, role) in enumerate(reference_items):
            row = tk.Frame(references, bg=BLUE_SOFT if index == 0 else SURFACE, highlightbackground=BORDER, highlightthickness=1)
            row.pack(fill="x", pady=4)
            marker = tk.Label(row, text=f"0{index + 1}", font=("Segoe UI", 12, "bold"), fg=BLUE if index < 2 else GREEN, bg=row["bg"], width=5)
            marker.pack(side="left", padx=(8, 2), pady=12)
            text = tk.Frame(row, bg=row["bg"])
            text.pack(side="left", fill="x", expand=True, pady=9)
            tk.Label(text, text=citation, font=("Segoe UI", 9, "bold"), fg=CYAN, bg=row["bg"]).pack(anchor="w")
            tk.Label(text, text=title, font=("Microsoft YaHei UI", 10, "bold"), fg=INK, bg=row["bg"], wraplength=780, justify="left").pack(anchor="w", pady=(2, 1))
            tk.Label(text, text=role, font=("Microsoft YaHei UI", 9), fg=MUTED, bg=row["bg"], wraplength=820, justify="left").pack(anchor="w")

    def _next_work_page(self) -> str:
        return str(build_navigation_state(self.view_model)["current_page"])

    def _empty(self, parent: tk.Widget) -> None:
        self._title(parent, "导入一个标准 JSON", "MASTERS 接收上游文献记录或已经标准化的 case-input；原有 PolyCryst Schema 名称保留以兼容旧数据。")
        self._function_strip(parent, "上游标准 JSON 与关联数据文件", "检查格式、关键字段与可执行路线", "可计算的 case-input 任务")
        body = self._section(parent, "尚未载入任务")
        tk.Button(body, text="选择 JSON 文件", command=self.choose_case, bg=BLUE, fg="white", relief="flat", padx=20, pady=9).pack(anchor="w")

    def _page_import(self, parent: tk.Widget) -> None:
        vm = self.view_model
        if not vm:
            self._empty(parent)
            return
        self._workflow_page_intro(
            parent, "数据导入", "1. 数据导入",
            "先回答三个问题：文件格式是否正确、关键数据是否齐全、程序应该走哪条路线。",
            "标准 JSON 与关联衍射文件",
            "Schema、关键字段、坐标完整度与路线判定",
            "通过检查的可计算任务",
        )
        self._terminology_help(parent, ("JSON Schema", "ASU", "空间群"))
        cards = tk.Frame(parent, bg=BG)
        cards.pack(fill="x", padx=22)
        tone = "green" if vm["schema_valid"] else "red"
        items = [
            ("JSON Schema", "通过" if vm["schema_valid"] else "未通过", "正式 1.0.0 数据结构", tone),
            ("坐标类型", vm["coordinate"]["scope"], f"来源原子 {vm['coordinate']['source_atom_count']} 个", "blue"),
            ("空间群", vm["symmetry"]["source_symbol"], vm["symmetry"]["completion_status"], "blue"),
            ("处理路线", vm["route_label"], vm["route_status"], "amber" if vm["human_review_items"] else "green"),
        ]
        for col, args in enumerate(items):
            card = self._card(cards, *args)
            card.grid(row=0, column=col, sticky="nsew", padx=7, pady=4)
            cards.grid_columnconfigure(col, weight=1)

        body = self._section(parent, "程序判定", "这里显示输入触发的路线；后续程序不会把有坐标的结构误送入默认全局搜索。")
        if vm.get("selected_source_kind") == "literature_record":
            action = "已新建" if vm.get("derived_case_created") else "已复用"
            tk.Label(body, text=f"上游 Literature Record 已识别；{action}可计算 case-input。", font=("Microsoft YaHei UI", 9, "bold"), fg=GREEN, bg=PANEL).pack(anchor="w", pady=(0, 7))
        tk.Label(body, text=vm["route_label"], font=("Microsoft YaHei UI", 13, "bold"), fg=BLUE, bg=PANEL).pack(anchor="w")
        for reason in vm["route_reasons"]:
            tk.Label(body, text=f"• {reason}", font=("Microsoft YaHei UI", 10), fg=INK, bg=PANEL, wraplength=850, justify="left").pack(anchor="w", pady=2)

        checks = self._section(parent, "数据问题清单", "红色问题会阻止继续；黄色项目需要记录或人工确认；蓝色项目可以由程序补全。")
        issue_groups = [
            ("致命错误", vm["fatal_errors"], RED),
            ("警告", vm["warnings"], AMBER),
            ("可自动补全", vm["auto_completions"], BLUE),
            ("需人工确认", vm["human_review_items"], AMBER),
        ]
        any_issue = False
        for label, issues, color in issue_groups:
            if not issues:
                continue
            any_issue = True
            tk.Label(checks, text=f"{label}（{len(issues)}）", font=("Microsoft YaHei UI", 10, "bold"), fg=color, bg=PANEL).pack(anchor="w", pady=(8, 3))
            for issue in issues:
                message = issue.get("message") or issue.get("message_zh") or str(issue)
                tk.Label(checks, text=f"• {message}", font=("Microsoft YaHei UI", 9), fg=INK, bg=PANEL, wraplength=850, justify="left").pack(anchor="w", pady=1)
        if not any_issue:
            tk.Label(checks, text="✓ 没有待处理问题，可以继续。", font=("Microsoft YaHei UI", 10), fg=GREEN, bg=PANEL).pack(anchor="w", pady=8)

        next_action = self._section(parent, "下一步操作", "输入检查通过后，进入重复单元和周期连接定义。")
        if vm.get("can_continue"):
            self._tech_button(
                next_action, "继续到分子定义  →", lambda: self.show_page("分子定义"), primary=True,
            ).pack(anchor="w")
        else:
            self._unavailable_action(
                next_action, "继续到分子定义", "标准 JSON 尚未通过 Schema 或仍有致命错误；请先修正数据问题清单中的红色项目。",
            ).pack(fill="x")

    def _page_polymer(self, parent: tk.Widget) -> None:
        self._workflow_page_intro(
            parent, "分子定义", "2. 分子定义",
            "明确一个重复单元包含哪些原子、原子之间怎样成键，以及周期链从哪里连接。",
            "重复单元原子、键与周期连接端口",
            "化学图、键级、端口数量与定义版本",
            "可用于建立无限周期链的定义",
        )
        self._terminology_help(parent, ("重复单元", "PBC"))

        definition_ready = False
        if self.loaded_polymer_definition:
            definition_ready = bool((self.loaded_polymer_definition.get("repeat_graph") or {}).get("atoms"))
        elif self.view_model:
            case_chemistry = load_json(self.view_model["case_path"]).get("chemistry") or {}
            definition_ready = bool((case_chemistry.get("repeat_graph") or {}).get("atoms"))

        actions = self._section(parent, "重复单元定义库", "定义文件与文献晶体结构分开保存；同一个定义可被多篇文献复用，并用哈希防止静默覆盖。")
        self._tech_button(
            actions, "图形化新建 / 编辑", self._open_polymer_editor, primary=not definition_ready,
        ).pack(side="left")
        self._tech_button(actions, "导入定义 JSON", self._choose_polymer_definition).pack(side="left", padx=8)
        self._tech_button(actions, "生成聚乙烯模板", self._write_polymer_template).pack(side="left")
        if self.loaded_polymer_definition:
            self._tech_button(actions, "取消当前显式定义", self._clear_polymer_definition).pack(side="left", padx=9)
        tk.Label(actions, text="非聚乙烯体系可从示例模板复制后修改。", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).pack(side="left", padx=10)
        if definition_ready:
            next_action = self._section(parent, "下一步操作", "重复单元已经包含原子和周期连接信息，可进入晶体学处理继续核对。")
            self._tech_button(
                next_action, "继续到晶体学处理  →", lambda: self.show_page("晶体学处理"), primary=True,
            ).pack(anchor="w")

        graph: dict[str, Any] = {}
        chemistry: dict[str, Any] = {}
        source_label = "尚未载入定义"
        if self.loaded_polymer_definition:
            chemistry = self.loaded_polymer_definition
            graph = chemistry.get("repeat_graph") or {}
            source_label = "当前显示：刚导入的定义库文件"
        elif self.view_model:
            case = load_json(self.view_model["case_path"])
            chemistry = case.get("chemistry") or {}
            graph = chemistry.get("repeat_graph") or {}
            source_label = "当前显示：本任务 case-input 中的定义"

        if not graph:
            empty = self._section(parent, "等待重复单元定义")
            tk.Label(empty, text="请导入定义 JSON，或先载入一个包含 chemistry.repeat_graph 的任务。", font=("Microsoft YaHei UI", 10), fg=MUTED, bg=PANEL).pack(anchor="w")
            return

        overview = self._section(parent, "定义概览", source_label)
        summary = tk.Frame(overview, bg=PANEL)
        summary.pack(fill="x")
        items = [
            ("聚合物", str(chemistry.get("polymer_name") or chemistry.get("name") or "—"), "blue"),
            ("重复式", str(graph.get("formula") or "—"), "blue"),
            ("原子 / 键", f"{len(graph.get('atoms') or [])} / {len(graph.get('bonds') or [])}", "green"),
            ("连接端口", str(len(graph.get("connection_ports") or [])), "amber"),
        ]
        for index, item in enumerate(items):
            card = self._card(summary, item[0], item[1], tone=item[2])
            card.grid(row=0, column=index, sticky="nsew", padx=5)
            summary.grid_columnconfigure(index, weight=1)

        bonds_body = self._section(parent, "原子与单元内化学键", "这里描述一个重复单元自身的化学结构；跨晶胞成键不放在本表中。")
        atoms_text = "，".join(f"{a.get('atom_id')}({a.get('element')})" for a in graph.get("atoms") or [])
        tk.Label(bonds_body, text="原子：" + atoms_text, font=("Microsoft YaHei UI", 9), fg=INK, bg=PANEL, wraplength=850, justify="left").pack(anchor="w", pady=(0, 7))
        for bond in graph.get("bonds") or []:
            text = f"{bond.get('bond_id')}：{bond.get('atom_1')} — {bond.get('atom_2')}，键级 {bond.get('order')}"
            tk.Label(bonds_body, text="• " + text, font=("Microsoft YaHei UI", 9), fg=INK, bg=PANEL).pack(anchor="w", pady=2)

        ports_body = self._section(parent, "周期连接端口", "端口告诉程序：本晶胞中的哪个原子，要与相邻晶胞中的哪个端口成键。平移 [0,0,1] 表示沿工作晶胞 c 轴前进一个晶胞。")
        for port in graph.get("connection_ports") or []:
            translation = port.get("cell_translation_working", "未指定")
            text = f"{port.get('port_id')}：原子 {port.get('atom_id')} → {port.get('connects_to_port')}，键级 {port.get('bond_order')}，晶胞平移 {translation}"
            tk.Label(ports_body, text="• " + text, font=("Microsoft YaHei UI", 9), fg=INK, bg=PANEL, wraplength=850, justify="left").pack(anchor="w", pady=3)

    def _choose_polymer_definition(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择 MASTERS 重复单元定义 JSON",
            initialdir=str(self.project_root),
            filetypes=[("JSON", "*.json"), ("所有文件", "*.*")],
        )
        if not selected:
            return
        try:
            result = register_polymer_definition(selected, self.polymer_schema_path, self.polymer_registry)
        except Exception as exc:
            messagebox.showerror("定义检查未通过", str(exc), parent=self)
            return
        self.loaded_polymer_definition = result["payload"]
        self.loaded_polymer_definition_path = result["path"]
        self.show_page("分子定义")
        messagebox.showinfo("重复单元定义已登记", f"机器检查通过，并已保存到：\n{result['path']}", parent=self)

    def _definition_for_editor(self) -> dict[str, Any] | None:
        if self.loaded_polymer_definition:
            return self.loaded_polymer_definition
        if not self.view_model:
            return None
        case = load_json(self.view_model["case_path"])
        chemistry = case.get("chemistry") or {}
        graph = dict(chemistry.get("repeat_graph") or {})
        if not graph:
            return None
        graph.pop("source_refs", None)
        if graph.get("origin") not in {"source_reported", "project_registry", "derived_from_coordinates", "human_supplied"}:
            graph["origin"] = "human_supplied"
        return {
            "schema_id": "urn:masters:schema:polymer-definition:1.0.0",
            "schema_version": "1.0.0",
            "definition_id": f"{chemistry.get('polymer_id', 'polymer')}_definition_v1",
            "polymer_name": chemistry.get("name", ""),
            "aliases": [],
            "sequence_rule": chemistry.get("sequence_rule", "unknown"),
            "regioregularity": chemistry.get("regioregularity", "unknown"),
            "tacticity": chemistry.get("tacticity", "unknown"),
            "target_conformation": chemistry.get("target_conformation"),
            "repeat_graph": graph,
            "source": {"kind": "case_input_copy", "citation": "", "note": "从当前任务复制，保存前必须重新核对。"},
        }

    def _open_polymer_editor(self) -> None:
        PolymerDefinitionEditor(
            self,
            self.polymer_schema_path,
            self._definition_for_editor(),
            self._on_polymer_editor_saved,
            self.polymer_registry / "用户编辑",
        )

    def _on_polymer_editor_saved(self, path: Path, _payload: dict[str, Any]) -> None:
        try:
            result = register_polymer_definition(path, self.polymer_schema_path, self.polymer_registry)
        except Exception as exc:
            messagebox.showerror("登记失败", str(exc), parent=self)
            return
        self.loaded_polymer_definition = result["payload"]
        self.loaded_polymer_definition_path = result["path"]
        self.show_page("分子定义")
        messagebox.showinfo("定义已保存并登记", f"编辑文件：\n{path}\n\n定义库副本：\n{result['path']}", parent=self)

    def _write_polymer_template(self) -> None:
        destination = self.polymer_registry / "模板" / "polyethylene_definition_example.json"
        path = write_polyethylene_template(destination)
        report = validate_polymer_definition(load_json(path), self.polymer_schema_path)
        if not report["valid"]:
            messagebox.showerror("模板生成失败", "内部模板没有通过验证。", parent=self)
            return
        self.loaded_polymer_definition = load_json(path)
        self.loaded_polymer_definition_path = str(path)
        self.show_page("分子定义")
        messagebox.showinfo("模板已生成", f"可复制并编辑此文件：\n{path}", parent=self)

    def _clear_polymer_definition(self) -> None:
        self.loaded_polymer_definition = None
        self.loaded_polymer_definition_path = None
        self.show_page("分子定义")

    def _page_crystallography(self, parent: tk.Widget) -> None:
        vm = self.view_model
        if not vm:
            self._empty(parent)
            return
        self._workflow_page_intro(
            parent, "晶体学处理", "3. 晶体学处理",
            "把文献的来源表示，转换为可复核的完整晶胞和链轴沿 c 的计算表示。每次转换都保留来源。",
            "晶胞、空间群、来源坐标与人工假设",
            "对称操作、ASU 展开、周期去重与连接拓扑",
            "完整工作晶胞与实验结构基线 · S0",
        )
        self._terminology_help(parent, ("ASU", "空间群", "P1", "PBC", "S0"))
        workflow = vm.get("workflow") or {}
        pipeline = self._section(parent, "CRYSTAL PIPELINE", "标准 JSON 依次经过对称补全、ASU 展开、人工确认和 S0 实验基线冻结。")
        track = tk.Frame(pipeline, bg=PANEL)
        track.pack(fill="x", pady=(4, 8))
        steps = workflow.get("steps") or []
        for index, step in enumerate(steps):
            complete = step["complete"]
            cell = tk.Frame(track, bg=GREEN_SOFT if complete else SURFACE, highlightbackground=GREEN if complete else BORDER, highlightthickness=1)
            cell.pack(side="left", fill="x", expand=True, padx=(0 if index == 0 else 5, 0))
            tk.Label(cell, text="●" if complete else "○", font=("Segoe UI Symbol", 12), fg=GREEN if complete else MUTED, bg=cell["bg"]).pack(side="left", padx=(12, 7), pady=12)
            labels = tk.Frame(cell, bg=cell["bg"])
            labels.pack(side="left", fill="x", expand=True, pady=8)
            tk.Label(labels, text=step["code"], font=("Segoe UI", 8, "bold"), fg=CYAN, bg=cell["bg"]).pack(anchor="w")
            tk.Label(labels, text=step["label"], font=("Microsoft YaHei UI", 9, "bold"), fg=INK, bg=cell["bg"]).pack(anchor="w")

        action_bar = tk.Frame(pipeline, bg=PANEL)
        action_bar.pack(fill="x", pady=(6, 0))
        if not workflow.get("prepared_case"):
            self._tech_button(action_bar, "▶  执行晶体学准备", lambda: self._prepare_crystallography_async(), primary=True).pack(side="left")
            tk.Label(action_bar, text="补全空间群操作、展开 ASU、周期去重并建立工作表示", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).pack(side="left", padx=14)
        elif not workflow.get("confirmed_case"):
            prepared_case = load_json(workflow["prepared_case"])
            proposed = [
                item for item in prepared_case.get("assumption_manifest", [])
                if item.get("status") == "proposed"
            ]
            self.assumption_accept_vars = {}
            for item in proposed:
                assumption_id = item["assumption_id"]
                variable = tk.BooleanVar(value=False)
                self.assumption_accept_vars[assumption_id] = variable
                value = item.get("value")
                label = f"确认：{item.get('subject', assumption_id)}"
                if value is not None:
                    label += f" = {value}"
                tk.Checkbutton(
                    action_bar, text=label, variable=variable,
                    bg=PANEL, fg=INK, selectcolor=SURFACE, activebackground=PANEL, activeforeground=INK,
                    font=("Microsoft YaHei UI", 9), wraplength=850, justify="left",
                ).pack(anchor="w", pady=(0, 3))
            if not proposed:
                tk.Label(
                    action_bar, text="没有待审核假设；确认后将冻结当前完整结构。",
                    bg=PANEL, fg=MUTED, font=("Microsoft YaHei UI", 9),
                ).pack(anchor="w", pady=(0, 6))
            self._tech_button(action_bar, "确认假设并冻结结构", self._confirm_assumptions_async, primary=True).pack(anchor="w")
        elif not workflow.get("s0_record"):
            historical_s0 = vm["stages"][0]["status"].startswith("complete")
            button_text = "建立当前工作流 S0" if historical_s0 else "生成 S0 与实验 Fcalc"
            self._tech_button(action_bar, button_text, self._build_s0_async, primary=True).pack(side="left")
            explanation = (
                "记录中已有历史 S0 结果；现在生成当前工作流的可追溯 S0 文件，供新冻结的 DFT 参数生成 S1。"
                if historical_s0
                else "保持实验晶胞和文献坐标不变，生成不可覆盖的实验基线"
            )
            tk.Label(
                action_bar, text=explanation, font=("Microsoft YaHei UI", 9), fg=MUTED,
                bg=PANEL, wraplength=760, justify="left",
            ).pack(side="left", padx=14)
        else:
            tk.Label(action_bar, text="✓ 晶体学准备、人工确认与 S0 基线均已完成", font=("Microsoft YaHei UI", 10, "bold"), fg=GREEN, bg=PANEL).pack(anchor="w")
        body = self._section(parent, "三种结构表示", "“来源表示”忠实保存文献；“标准表示”便于晶体学核对；“工作表示”供后续计算使用。")
        for index, item in enumerate(vm["representations"]):
            row = tk.Frame(body, bg=BLUE_SOFT if index == 2 else SURFACE)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=item["label"], width=20, anchor="w", font=("Microsoft YaHei UI", 10, "bold"), fg=INK, bg=row["bg"]).pack(side="left", padx=12, pady=11)
            detail = f"状态：{item['status']}    坐标：{item['coordinate_scope']}    原子数：{item['atom_count']}    空间群：{item['space_group']}    {item['cell']}"
            tk.Label(row, text=detail, anchor="w", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=row["bg"], wraplength=650, justify="left").pack(side="left", fill="x", expand=True, padx=8)

        facts = self._section(parent, "输入中的关键事实")
        c = vm["coordinate"]
        lines = [
            f"坐标范围：{c['scope']}；氢原子：{c['hydrogen']}；重原子：{c['heavy_atoms']}；占位率：{c['occupancy']}",
            f"来源空间群：{vm['symmetry']['source_symbol']}；标准空间群：{vm['symmetry']['standard_symbol']}",
            f"实验晶胞：a={vm['cell'].get('a_angstrom', '—')}，b={vm['cell'].get('b_angstrom', '—')}，c={vm['cell'].get('c_angstrom', '—')} Å",
        ]
        for line in lines:
            tk.Label(facts, text=f"• {line}", font=("Microsoft YaHei UI", 10), fg=INK, bg=PANEL, justify="left").pack(anchor="w", pady=3)

        assumptions = self._section(parent, "假设与人工确认", "程序必须把假设单独列出，不能把“未报道”悄悄改成确定值。")
        if vm["assumptions"]:
            for item in vm["assumptions"]:
                aid = item.get("assumption_id", "未命名")
                status = item.get("status", "unknown")
                reason = item.get("reason") or item.get("reason_zh") or ""
                tk.Label(assumptions, text=f"• {aid}  [{status}]  {reason}", font=("Microsoft YaHei UI", 9), fg=INK, bg=PANEL, wraplength=850, justify="left").pack(anchor="w", pady=3)
        else:
            tk.Label(assumptions, text="没有登记假设。", font=("Microsoft YaHei UI", 10), fg=MUTED, bg=PANEL).pack(anchor="w")

    def _tech_button(
        self, parent: tk.Widget, text: str, command: Callable[[], None], *,
        primary: bool = False, role: str | None = None,
    ) -> tk.Button:
        resolved_role = role or ("primary" if primary else "secondary")
        palettes = {
            "primary": (BLUE_DARK, "white", BLUE_HOVER),
            "secondary": (SURFACE_ELEVATED, TEXT_SECONDARY, SURFACE_HOVER),
            "tertiary": (PANEL, MUTED, SURFACE),
            "danger": (RED_SOFT, RED, "#F5D8DD"),
        }
        background, foreground, active = palettes.get(resolved_role, palettes["secondary"])
        button = tk.Button(
            parent,
            text=text,
            command=command,
            font=(FONT_UI, 9, "bold"),
            bg=background,
            fg=foreground,
            activebackground=active,
            activeforeground="white" if resolved_role == "primary" else INK,
            disabledforeground=TEXT_DISABLED,
            relief="flat",
            borderwidth=0,
            highlightbackground=BORDER,
            highlightcolor=BLUE,
            highlightthickness=1,
            padx=15,
            pady=8,
            cursor="hand2",
            takefocus=True,
        )
        button.bind("<Enter>", lambda _event, widget=button: widget.configure(bg=active) if str(widget["state"]) != "disabled" else None)
        button.bind("<Leave>", lambda _event, widget=button: widget.configure(bg=background) if str(widget["state"]) != "disabled" else None)
        button.bind("<FocusIn>", lambda _event, widget=button: widget.configure(highlightbackground=BLUE, highlightthickness=2))
        button.bind("<FocusOut>", lambda _event, widget=button: widget.configure(highlightbackground=BORDER, highlightthickness=1))
        return button

    def _status_badge(self, parent: tk.Widget, status: str, label: str | None = None) -> tk.Label:
        visual = status_style(status)
        return tk.Label(
            parent,
            text=f"{visual['icon']}  {label or visual['label']}",
            font=(FONT_UI, 8, "bold"), fg=visual["fg"], bg=visual["bg"],
            padx=9, pady=4,
        )

    def _workflow_async(self, label: str, function: Callable[[], dict[str, Any]], target_page: str) -> None:
        self._set_activity("running", label)

        def worker() -> None:
            try:
                result = function()
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error(label, e))
                return
            self.after(0, lambda: self._finish_workflow_action(label, result, target_page))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_workflow_action(self, label: str, result: dict[str, Any], target_page: str) -> None:
        self._set_activity("complete", label + "完成")
        if self.loaded_source_path:
            self.load_case(self.loaded_source_path, target_page=target_page)
        messagebox.showinfo(label, f"操作完成：{result.get('status', 'complete')}", parent=self)

    def _finish_workflow_error(self, label: str, error: Exception) -> None:
        self._set_activity("failed", label + "失败")
        messagebox.showerror(label + "失败", str(error), parent=self)

    def _prepare_crystallography_async(self) -> None:
        assert self.view_model is not None
        self._workflow_async(
            "晶体学处理",
            lambda: prepare_crystallography_step(
                self.view_model["case_path"], self.project_root / "output" / "gui_workflows", self.schema_path
            ),
            "晶体学处理",
        )

    def _confirm_assumptions_async(self) -> None:
        assert self.view_model is not None
        prepared = self.view_model["workflow"].get("prepared_case")
        self._workflow_async(
            "人工确认",
            lambda: confirm_assumptions_step(
                prepared,
                self.project_root / "output" / "gui_workflows",
                self.schema_path,
                accepted_assumption_ids={
                    assumption_id for assumption_id, variable in self.assumption_accept_vars.items()
                    if variable.get()
                },
            ),
            "晶体学处理",
        )

    def _build_s0_async(self) -> None:
        assert self.view_model is not None
        confirmed = self.view_model["workflow"].get("confirmed_case")
        self._workflow_async(
            "建立 S0",
            lambda: build_s0_step(
                confirmed,
                self.project_root / "output" / "gui_workflows",
                self.project_root / "schemas" / "polycryst_s0_record_v1.schema.json",
            ),
            "结构优化",
        )

    def _page_search(self, parent: tk.Widget) -> None:
        vm = self.view_model
        if not vm:
            self._empty(parent)
            return
        self._workflow_page_intro(
            parent, "候选搜索", "4. 候选搜索",
            "只有坐标缺失、需要结构重建，或建立独立盲测任务时才启用；有可信坐标的正常任务会明确跳过。",
            "重复单元、晶胞/空间群约束与衍射数据",
            "路线适用性、约束、几何、快速能量与衍射失配",
            "可复现的搜索计划与经过初筛的候选集合",
        )
        self._terminology_help(parent, ("采样", "硬约束", "Pareto", "Fcalc"))
        case_path = vm["case_path"]
        try:
            recommendation = build_search_plan(case_path)
        except Exception as exc:
            body = self._section(parent, "无法建立搜索建议")
            tk.Label(body, text=str(exc), font=("Microsoft YaHei UI", 10), fg=RED, bg=PANEL, wraplength=850, justify="left").pack(anchor="w")
            return
        saved = discover_search_plans(vm["case_id"], self.project_root / "output" / "gui_search_plans")
        configured_plan = next((item for item in saved if item["plan"].get("status") == "configured"), None)

        cards = tk.Frame(parent, bg=BG)
        cards.pack(fill="x", padx=23)
        search_class_labels = {
            "skip": "正常路线跳过", "local_sampling": "局部采样", "constrained_reconstruction": "受约束重建",
            "global_search": "全局搜索", "blind_benchmark": "独立盲测", "blocked": "暂时阻止",
        }
        card_items = [
            ("来源路线", vm["route_label"], vm["route_status"], "blue"),
            ("搜索判定", search_class_labels.get(recommendation["route"]["search_class"], recommendation["route"]["search_class"]), recommendation["route"]["reason"], "green" if recommendation["status"] == "not_required" else "amber"),
            ("推荐算法", recommendation["algorithm"]["label"], recommendation["algorithm"]["purpose"], "blue"),
            ("衍射约束", str(len(recommendation["constraints"]["diffraction_inputs"])), "按独立指标参与筛选", "green"),
        ]
        for column, item in enumerate(card_items):
            card = self._card(cards, *item)
            card.grid(row=0, column=column, sticky="nsew", padx=7, pady=4)
            cards.grid_columnconfigure(column, weight=1)

        decision = self._section(parent, "为什么搜索或为什么跳过", "程序先依据坐标完整度判定路线，不会因为安装了搜索工具就对所有结构进行全局搜索。")
        color = GREEN if recommendation["status"] == "not_required" else (RED if recommendation["status"] == "blocked" else AMBER)
        tk.Label(decision, text=recommendation["route"]["reason"], font=("Microsoft YaHei UI", 11, "bold"), fg=color, bg=PANEL, wraplength=850, justify="left").pack(anchor="w")
        if recommendation["status"] == "not_required":
            tk.Label(decision, text="具有完整且可信坐标的任务继续执行 S0/S1/S2，用于建立实验基线、局部精修和性质计算结构。若要评价搜索算法，应另建 blind_benchmark 计划并隐藏文献坐标。", font=(FONT_UI, 9), fg=MUTED, bg=PANEL, wraplength=850, justify="left").pack(anchor="w", pady=(7, 0))
            if saved and not configured_plan:
                self._tech_button(
                    decision, "继续到结构优化  →", lambda: self.show_page("结构优化"), primary=True,
                ).pack(anchor="w", pady=(12, 0))

        space = self._section(parent, "本次允许变化什么", "搜索变量是程序可以改变的量；硬约束在候选生成期间始终保持。")
        left = tk.Frame(space, bg=PANEL)
        left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        tk.Label(left, text="搜索变量", font=("Microsoft YaHei UI", 10, "bold"), fg=CYAN, bg=PANEL).pack(anchor="w", pady=(0, 5))
        variables = recommendation["search_space"]["variables"]
        tk.Label(left, text="、".join(variables) if variables else "无：正常路线使用文献结构", font=("Microsoft YaHei UI", 9), fg=INK, bg=PANEL, wraplength=410, justify="left").pack(anchor="w")
        right = tk.Frame(space, bg=PANEL)
        right.pack(side="left", fill="both", expand=True)
        tk.Label(right, text="固定约束", font=("Microsoft YaHei UI", 10, "bold"), fg=GREEN, bg=PANEL).pack(anchor="w", pady=(0, 5))
        constraints = recommendation["constraints"]
        constraint_text = f"聚合物连接：硬约束；链周期：硬约束；晶胞：{constraints['experimental_cell']}；空间群：{constraints['space_group']}"
        tk.Label(right, text=constraint_text, font=("Microsoft YaHei UI", 9), fg=INK, bg=PANEL, wraplength=410, justify="left").pack(anchor="w")

        algorithms = self._collapsible_section(parent, "算法对照（按需展开）", "算法负责提出候选；能量模型负责评价候选；衍射负责检验候选。", expanded=False)
        for code in ("systematic_enumeration", "random_sampling", "evolutionary", "hybrid_evolutionary"):
            item = ALGORITHMS[code]
            row = tk.Frame(algorithms, bg=BLUE_SOFT if code == recommendation["algorithm"]["code"] else SURFACE)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=item["label"], width=19, anchor="w", font=("Microsoft YaHei UI", 9, "bold"), fg=BLUE, bg=row["bg"]).pack(side="left", padx=11, pady=8)
            tk.Label(row, text=item["purpose"], font=("Microsoft YaHei UI", 9), fg=INK, bg=row["bg"], wraplength=650, justify="left").pack(side="left", fill="x", expand=True)

        energy_models = self._collapsible_section(
            parent,
            "能量模型与工具选择（高级）",
            "程序依据元素、电荷、键型和周期连接给出适用性，不用固定权重打分；快速模型仍须用 DFT 子集交叉验证。",
            expanded=False,
        )
        try:
            energy_assessment = build_energy_model_assessment(case_path)
        except Exception as exc:
            tk.Label(
                energy_models, text=f"无法评估：{exc}", font=("Microsoft YaHei UI", 9),
                fg=RED, bg=PANEL, wraplength=850, justify="left",
            ).pack(anchor="w")
            energy_assessment = None
        if energy_assessment:
            profile = energy_assessment["chemical_profile"]
            profile_text = (
                f"化学式 {profile['formula']}  ·  元素 {', '.join(profile['elements'])}  ·  "
                f"每重复单元净电荷 {profile['net_charge_per_repeat']}  ·  "
                f"芳香/多重键 {'有' if profile['conjugation_sensitive'] else '未检出'}"
            )
            tk.Label(
                energy_models, text=profile_text, font=("Microsoft YaHei UI", 9, "bold"),
                fg=CYAN, bg=PANEL, wraplength=850, justify="left",
            ).pack(anchor="w", pady=(0, 7))
            status_labels = {
                "recommended": "推荐", "alternative": "可选", "recommended_after_setup": "配置后推荐",
                "incompatible": "不兼容", "coverage_check_required": "需核对覆盖",
                "manual_parameterization_required": "需人工参数化", "required_after_calibration": "校准后必需",
            }
            status_colors = {
                "recommended": GREEN, "alternative": BLUE, "recommended_after_setup": AMBER,
                "incompatible": RED, "coverage_check_required": AMBER,
                "manual_parameterization_required": AMBER, "required_after_calibration": GREEN,
            }
            for tool in energy_assessment["tools"]:
                row = tk.Frame(energy_models, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
                row.pack(fill="x", pady=3)
                tk.Label(
                    row, text=tool["label"], width=29, anchor="w", font=("Microsoft YaHei UI", 9, "bold"),
                    fg=INK, bg=SURFACE,
                ).pack(side="left", padx=(10, 4), pady=8)
                tk.Label(
                    row, text=status_labels.get(tool["status"], tool["status"]), width=12,
                    font=("Microsoft YaHei UI", 8, "bold"), fg=status_colors.get(tool["status"], MUTED), bg=SURFACE,
                ).pack(side="left")
                tk.Label(
                    row, text=tool["reason"], font=("Microsoft YaHei UI", 8), fg=MUTED,
                    bg=SURFACE, wraplength=500, justify="left",
                ).pack(side="left", fill="x", expand=True, padx=(4, 10))

            blockers = energy_assessment["blocking_conditions"]
            blocker_text = (
                "正式运行前阻断项：" + "；".join(blockers)
                if blockers else "未发现模型选择层面的阻断项；仍需完成参数、运行环境和 DFT 交叉验证。"
            )
            tk.Label(
                energy_models, text=blocker_text, font=("Microsoft YaHei UI", 8, "bold"),
                fg=RED if blockers else GREEN, bg=PANEL, wraplength=850, justify="left",
            ).pack(anchor="w", pady=(7, 6))

            compatible_fast = [
                tool for tool in energy_assessment["tools"]
                if tool["role"] == "fast_prescreen"
                and tool["status"] not in {"incompatible", "coverage_check_required"}
            ]
            self.energy_model_choices = {
                f"{tool['label']}  ·  {status_labels.get(tool['status'], tool['status'])}": tool["code"]
                for tool in compatible_fast
            }
            preferred = energy_assessment["recommendation"]["preferred_fast_model"]
            selected_display = next(
                (label for label, code in self.energy_model_choices.items() if code == preferred),
                next(iter(self.energy_model_choices), ""),
            )
            self.energy_model_var = tk.StringVar(value=selected_display)
            self.energy_model_rationale_var = tk.StringVar(value=energy_assessment["recommendation"]["reason"])
            decision_form = tk.Frame(energy_models, bg=PANEL)
            decision_form.pack(fill="x", pady=(3, 0))
            selector = ttk.Combobox(
                decision_form, textvariable=self.energy_model_var,
                values=tuple(self.energy_model_choices), state="readonly", width=36,
            )
            selector.pack(side="left", padx=(0, 7), ipady=3)
            rationale_entry = tk.Entry(
                decision_form, textvariable=self.energy_model_rationale_var, bg=SURFACE,
                fg=INK, insertbackground=INK, relief="flat",
            )
            rationale_entry.pack(side="left", fill="x", expand=True, padx=(0, 7), ipady=5)
            self._tech_button(
                decision_form, "记录本次模型选择", self._save_energy_model_decision,
            ).pack(side="left")
            tk.Label(
                energy_models,
                text="最终模型固定为 Quantum ESPRESSO + PBE-D3；确认快速模型不等于已经完成参数化或验证。",
                font=("Microsoft YaHei UI", 8), fg=MUTED, bg=PANEL,
            ).pack(anchor="w", pady=(6, 0))

        config = self._section(parent, "保存搜索计划", "这里只生成可复核的配置，不会立即启动大量计算。真正执行前还需建立候选生成器和运行前检查。")
        form = tk.Frame(config, bg=PANEL)
        form.pack(fill="x")
        self.search_algorithm_choices = {
            f"{ALGORITHMS[code]['label']}  ·  {code}": code for code in ALGORITHMS if code != "none"
        }
        recommended_code = recommendation["algorithm"]["code"] if recommendation["algorithm"]["code"] != "none" else "evolutionary"
        recommended_display = next(label for label, code in self.search_algorithm_choices.items() if code == recommended_code)
        self.search_algorithm_var = tk.StringVar(value=recommended_display)
        self.search_population_var = tk.StringVar(value=str(recommendation["limits"]["population_size"]))
        self.search_minimum_var = tk.StringVar(value=str(recommendation["limits"]["minimum_candidates"]))
        self.search_maximum_var = tk.StringVar(value=str(recommendation["limits"]["maximum_candidates"]))
        self.search_stall_var = tk.StringVar(value=str(recommendation["limits"]["stall_generations"]))
        self.search_seed_var = tk.StringVar(value=str(recommendation["reproducibility"]["random_seed"]))
        fields = [
            ("算法", self.search_algorithm_var, tuple(self.search_algorithm_choices)),
            ("种群规模", self.search_population_var, None), ("最低候选数", self.search_minimum_var, None),
            ("最大候选数", self.search_maximum_var, None), ("停滞代数", self.search_stall_var, None), ("随机种子", self.search_seed_var, None),
        ]
        for index, (label, variable, choices) in enumerate(fields):
            field = tk.Frame(form, bg=PANEL)
            field.grid(row=0, column=index, sticky="ew", padx=5, pady=5)
            form.grid_columnconfigure(index, weight=1)
            tk.Label(field, text=label, font=("Microsoft YaHei UI", 8, "bold"), fg=MUTED, bg=PANEL).pack(anchor="w")
            if choices:
                widget = ttk.Combobox(field, textvariable=variable, values=choices, state="readonly", width=18)
            else:
                widget = tk.Entry(field, textvariable=variable, bg=SURFACE, fg=INK, insertbackground=INK, relief="flat", width=11)
            widget.pack(fill="x", ipady=4, pady=(3, 0))
        buttons = tk.Frame(config, bg=PANEL)
        buttons.pack(fill="x", pady=(9, 0))
        normal_label = "保存‘无需搜索’判定" if recommendation["status"] == "not_required" else "保存正常搜索计划"
        self._tech_button(
            buttons, normal_label, lambda: self._save_search_plan("normal"), primary=not bool(saved),
        ).pack(side="left")
        if (load_json(case_path).get("route_decision") or {}).get("blind_search_allowed_as_separate_task"):
            self._tech_button(buttons, "另存独立盲测计划", lambda: self._save_search_plan("blind_benchmark")).pack(side="left", padx=8)

        pipeline = self._collapsible_section(parent, "候选评价工具链（详细）", "每个功能可替换工具，但输出必须保留独立指标和来源。", expanded=False)
        for index, stage in enumerate(recommendation["evaluation_pipeline"], start=1):
            row = tk.Frame(pipeline, bg=SURFACE)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=f"{index:02d}", font=("Segoe UI", 10, "bold"), fg=CYAN, bg=SURFACE, width=5).pack(side="left", padx=(6, 0), pady=8)
            tk.Label(row, text=stage["stage"], font=("Consolas", 9, "bold"), fg=INK, bg=SURFACE, width=24, anchor="w").pack(side="left")
            tk.Label(row, text=" / ".join(stage["tool_options"]), font=("Microsoft YaHei UI", 8), fg=MUTED, bg=SURFACE, wraplength=560, justify="left").pack(side="left", fill="x", expand=True)
            tk.Label(row, text="必需" if stage["required"] else "可选", font=("Microsoft YaHei UI", 8, "bold"), fg=GREEN if stage["required"] else MUTED, bg=SURFACE, width=7).pack(side="right")

        records = self._section(parent, "已保存计划", "每个计划按内容哈希保存；修改参数会产生新文件，不覆盖旧计划。")
        if not saved:
            tk.Label(records, text="尚未保存搜索计划。", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).pack(anchor="w")
        for item in saved[:8]:
            plan = item["plan"]
            row = tk.Frame(records, bg=SURFACE)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=plan["mode"], width=18, anchor="w", font=("Consolas", 9, "bold"), fg=BLUE, bg=SURFACE).pack(side="left", padx=10, pady=8)
            tk.Label(row, text=plan["algorithm"]["label"], width=20, anchor="w", font=("Microsoft YaHei UI", 9), fg=INK, bg=SURFACE).pack(side="left")
            tk.Label(row, text=plan["status"], width=16, anchor="w", font=("Consolas", 8), fg=GREEN, bg=SURFACE).pack(side="left")
            tk.Label(row, text=Path(item["path"]).name, font=("Consolas", 8), fg=MUTED, bg=SURFACE).pack(side="left", fill="x", expand=True)

        candidate_root = self.project_root / "output" / "gui_candidates"
        candidates = discover_candidates(vm["case_id"], candidate_root)
        candidate_body = self._section(parent, "候选生成、登记、去重与 Pareto 初筛", "聚乙烯可运行可追溯的参考网格；其他聚合物目前可登记外部生成的 CIF。距离指纹只用于初筛，周期链拓扑仍须另行验证。")
        controls = tk.Frame(candidate_body, bg=PANEL)
        controls.pack(fill="x", pady=(0, 8))
        if configured_plan:
            polymer_name = str((load_json(case_path).get("chemistry") or {}).get("name", "")).strip().lower()
            pe_reference_available = polymer_name in {"polyethylene", "聚乙烯", "pe"}
            if pe_reference_available:
                self._tech_button(
                    controls,
                    "生成 216 个聚乙烯参考候选",
                    lambda p=configured_plan["path"]: self._generate_pe_reference_candidates_async(p),
                    primary=not bool(candidates),
                ).pack(side="left")
            self._tech_button(
                controls, "登记候选 CIF", lambda p=configured_plan["path"]: self._register_candidate_files(p),
                primary=not pe_reference_available and not bool(candidates),
            ).pack(side="left")
            self._tech_button(controls, "执行去重与 Pareto 初筛", self._screen_registered_candidates).pack(side="left", padx=8)
            tk.Label(controls, text=f"使用计划：{Path(configured_plan['path']).name}", font=("Consolas", 8), fg=MUTED, bg=PANEL).pack(side="left", padx=8)
        else:
            self._unavailable_action(
                controls, "生成或登记候选", "请先保存一个状态为 configured 的正常搜索或独立盲测计划。",
            ).pack(fill="x")
        if not candidates:
            tk.Label(candidate_body, text="尚未登记候选结构。", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).pack(anchor="w", pady=5)
        pareto_order = {"pareto": 0, "pending": 1, "unranked": 2, "dominated": 3}
        display_candidates = sorted(
            candidates,
            key=lambda item: (
                pareto_order.get(item["record"]["selection"].get("pareto_status"), 9),
                item["record"]["metrics"].get("diffraction_mismatch") if item["record"]["metrics"].get("diffraction_mismatch") is not None else float("inf"),
                item["record"]["metrics"].get("energy_per_repeat_ev") if item["record"]["metrics"].get("energy_per_repeat_ev") is not None else float("inf"),
                item["record"]["candidate_id"],
            ),
        )
        for item in display_candidates[:30]:
            record = item["record"]
            row = tk.Frame(candidate_body, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
            row.pack(fill="x", pady=3)
            generation_index = record["lineage"].get("generation_index")
            short_name = f"seed_{generation_index:04d}" if generation_index is not None else "外部候选"
            tk.Label(row, text=f"{short_name} · {record['candidate_id'][-8:]}", width=25, anchor="w", font=("Consolas", 8, "bold"), fg=BLUE, bg=SURFACE).pack(side="left", padx=9, pady=8)
            composition = " ".join(f"{key}{value}" for key, value in record["structure"]["composition"].items())
            tk.Label(row, text=f"{composition} · {record['structure']['atom_count']} atoms", width=20, anchor="w", font=("Consolas", 8), fg=INK, bg=SURFACE).pack(side="left")
            tk.Label(row, text=record["geometry_checks"]["status"], width=10, font=("Consolas", 8, "bold"), fg=GREEN if record["geometry_checks"]["status"] != "fail" else RED, bg=SURFACE).pack(side="left")
            metrics = record["metrics"]
            energy_text = f"{metrics['energy_per_repeat_ev']:.6f}" if metrics["energy_per_repeat_ev"] is not None else "—"
            diffraction_text = f"{metrics['diffraction_mismatch']:.6f}" if metrics["diffraction_mismatch"] is not None else "—"
            metric_text = f"E={energy_text} eV/repeat · R={diffraction_text}"
            tk.Label(row, text=metric_text, font=("Consolas", 8), fg=MUTED, bg=SURFACE).pack(side="left", fill="x", expand=True)
            tk.Label(row, text=record["selection"]["pareto_status"], width=10, font=("Consolas", 8, "bold"), fg=CYAN, bg=SURFACE).pack(side="right", padx=5)
            tk.Button(row, text="录入指标", command=lambda p=item["path"]: self._edit_candidate_metrics(p), bg=PANEL, fg=BLUE, relief="flat", padx=9, pady=4).pack(side="right", padx=4)

        if configured_plan and str((load_json(case_path).get("chemistry") or {}).get("name", "")).strip().lower() in {"polyethylene", "聚乙烯", "pe"}:
            note = self._section(parent, "聚乙烯参考生成器的边界", "此入口用于复现并解释旧示例的 216 个初始候选。")
            tk.Label(
                note,
                text="两条刚性全反式链固定在分数坐标 (0.25,0.25) 与 (0.75,0.75)；分别枚举 6 个绕 c 轴方位角，并枚举第二条链的 6 个轴向位移。晶胞固定为实验值，候选以 P1 显式保存。它是受约束参考网格，不等同于进化算法或通用全局搜索。",
                font=("Microsoft YaHei UI", 9), fg=AMBER, bg=PANEL, wraplength=900, justify="left",
            ).pack(anchor="w")

        energy_body = self._section(parent, "快速能量初筛", "先对去重代表结构做固定晶胞的低成本松弛；能量按化学重复单元归一化。AIREBO 只允许 C/H 烃类。")
        runtime = probe_lammps_runtime()
        energy_tasks = discover_energy_batches(vm["case_id"], self.project_root / "output" / "gui_energy_batches")
        representative_count = sum(
            item["record"]["geometry_checks"]["status"] != "fail"
            and item["record"]["selection"].get("is_representative") is True
            and item["record"]["selection"].get("retention_status") != "duplicate"
            for item in candidates
        )
        energy_controls = tk.Frame(energy_body, bg=PANEL)
        energy_controls.pack(fill="x", pady=(0, 8))
        tk.Label(
            energy_controls,
            text=runtime["message"], font=("Microsoft YaHei UI", 9, "bold"),
            fg=GREEN if runtime["ok"] else RED, bg=PANEL,
        ).pack(side="left", padx=(0, 12))
        self._tech_button(energy_controls, "检查 LAMMPS 环境", self._check_lammps_energy_runtime).pack(side="left")
        if runtime["ok"] and representative_count and not energy_tasks:
            self._tech_button(
                energy_controls, f"准备 AIREBO 任务（{representative_count} 个代表）",
                self._prepare_airebo_energy_async,
            ).pack(side="left", padx=8)
        elif energy_tasks:
            tk.Label(energy_controls, text="本案例已有能量任务，请使用下方任务行继续。", font=("Microsoft YaHei UI", 9), fg=CYAN, bg=PANEL).pack(side="left", padx=10)
        elif candidates and not representative_count:
            tk.Label(energy_controls, text="请先执行候选去重与初筛。", font=("Microsoft YaHei UI", 9), fg=AMBER, bg=PANEL).pack(side="left", padx=10)
        elif not candidates:
            tk.Label(energy_controls, text="尚无候选结构。", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).pack(side="left", padx=10)

        status_labels = {
            "prepared": "已准备", "finished_not_imported": "已计算，待导入", "results_imported": "能量已写回", "failed": "运行失败",
        }
        if not energy_tasks:
            tk.Label(energy_body, text="尚未建立快速能量任务。", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).pack(anchor="w")
        for task in energy_tasks[:6]:
            manifest = task["manifest"]
            row = tk.Frame(energy_body, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=manifest["task_id"], width=29, anchor="w", font=("Consolas", 8, "bold"), fg=BLUE, bg=SURFACE).pack(side="left", padx=9, pady=8)
            tk.Label(row, text=f"{len(manifest['candidates'])} 个 · AIREBO", width=18, anchor="w", font=("Microsoft YaHei UI", 8), fg=INK, bg=SURFACE).pack(side="left")
            tk.Label(row, text=status_labels[task["display_status"]], width=13, font=("Microsoft YaHei UI", 8, "bold"), fg=GREEN if task["display_status"] == "results_imported" else (RED if task["display_status"] == "failed" else AMBER), bg=SURFACE).pack(side="left")
            if task["display_status"] in {"prepared", "failed"}:
                tk.Button(row, text="运行并导入", command=lambda p=task["path"]: self._run_airebo_energy_async(p), bg=BLUE_DARK, fg="white", relief="flat", padx=10, pady=4).pack(side="right", padx=5)
            elif task["display_status"] == "finished_not_imported":
                tk.Button(row, text="导入结果", command=lambda p=task["path"]: self._import_airebo_energy_results(p), bg=BLUE_DARK, fg="white", relief="flat", padx=10, pady=4).pack(side="right", padx=5)
            tk.Label(row, text="固定晶胞 · 每重复单元 eV", font=("Microsoft YaHei UI", 8), fg=MUTED, bg=SURFACE).pack(side="right", padx=8)

        diffraction_body = self._section(parent, "实验衍射失配与 Pareto 保留", "使用快速能量松弛后的结构计算Fcalc；能量与衍射保持两个独立指标，不生成固定权重总分。")
        case_data = load_json(case_path)
        reflection_datasets = available_reflection_datasets(case_data)
        diffraction_batches = discover_diffraction_batches(vm["case_id"], self.project_root / "output" / "gui_diffraction_batches")
        diffraction_ready = sum(
            item["record"]["selection"].get("is_representative") is True
            and item["record"]["metrics"].get("energy_per_repeat_ev") is not None
            and bool(item["record"].get("evaluations"))
            for item in candidates
        )
        diffraction_controls = tk.Frame(diffraction_body, bg=PANEL)
        diffraction_controls.pack(fill="x", pady=(0, 8))
        if reflection_datasets:
            self.diffraction_dataset_choices = {
                f"{item['input_id']} · {item['kind']} · {len(item['reflections'])}条": item["input_id"]
                for item in reflection_datasets
            }
            self.diffraction_dataset_var = tk.StringVar(value=next(iter(self.diffraction_dataset_choices)))
            ttk.Combobox(
                diffraction_controls, textvariable=self.diffraction_dataset_var,
                values=tuple(self.diffraction_dataset_choices), state="readonly", width=48,
            ).pack(side="left", padx=(0, 8), ipady=4)
            if diffraction_ready:
                self._tech_button(
                    diffraction_controls, f"计算衍射失配（{diffraction_ready} 个）并更新 Pareto",
                    self._score_candidate_diffraction_async,
                ).pack(side="left")
            else:
                tk.Label(diffraction_controls, text="需先完成代表候选的快速能量松弛。", font=("Microsoft YaHei UI", 9), fg=AMBER, bg=PANEL).pack(side="left")
        else:
            tk.Label(
                diffraction_controls,
                text="当前案例没有可自动计算的 hkl＋Fobs/Iobs。PXRD完整曲线和峰表后端将在后续阶段接入；二维图像仍只保存来源。",
                font=("Microsoft YaHei UI", 9), fg=AMBER, bg=PANEL, wraplength=860, justify="left",
            ).pack(anchor="w")
        if not diffraction_batches:
            tk.Label(diffraction_body, text="尚未产生候选衍射评分记录。", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL).pack(anchor="w")
        for item in diffraction_batches[:5]:
            batch = item["batch"]
            row = tk.Frame(diffraction_body, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=batch["batch_id"], width=27, anchor="w", font=("Consolas", 8, "bold"), fg=BLUE, bg=SURFACE).pack(side="left", padx=9, pady=8)
            tk.Label(row, text=f"{batch['dataset']['kind']} · {len(batch['results'])} 个", width=19, anchor="w", font=("Microsoft YaHei UI", 8), fg=INK, bg=SURFACE).pack(side="left")
            tk.Label(row, text=f"Pareto {batch['pareto_summary']['pareto_retained']}/{batch['pareto_summary']['pareto_ranked']}", font=("Consolas", 8, "bold"), fg=GREEN, bg=SURFACE).pack(side="left")
            best = batch["results"][0]
            tk.Label(row, text=f"最佳衍射 R={best['diffraction_mismatch']:.5f}", font=("Consolas", 8), fg=CYAN, bg=SURFACE).pack(side="right", padx=10)

    def _save_search_plan(self, mode: str) -> None:
        if not self.view_model:
            return
        try:
            plan = build_search_plan(
                self.view_model["case_path"], mode=mode,
                algorithm=self.search_algorithm_choices.get(self.search_algorithm_var.get(), self.search_algorithm_var.get()),
                population_size=int(self.search_population_var.get()),
                minimum_candidates=int(self.search_minimum_var.get()),
                maximum_candidates=int(self.search_maximum_var.get()),
                stall_generations=int(self.search_stall_var.get()),
                random_seed=int(self.search_seed_var.get()),
            )
            result = save_search_plan(
                plan,
                self.project_root / "output" / "gui_search_plans",
                self.project_root / "schemas" / "masters_search_plan_v1.schema.json",
            )
        except Exception as exc:
            messagebox.showerror("无法保存搜索计划", str(exc), parent=self)
            return
        self.show_page("候选搜索")
        action = "已新建" if result["created"] else "已存在并复用"
        messagebox.showinfo("搜索计划已保存", f"{action}：\n{result['path']}\n\n本操作没有启动候选计算。", parent=self)

    def _save_energy_model_decision(self) -> None:
        if not self.view_model:
            return
        selected = self.energy_model_choices.get(self.energy_model_var.get(), "")
        if not selected:
            messagebox.showerror("无法记录模型选择", "当前没有通过适用性检查的快速能量模型。", parent=self)
            return
        try:
            result = save_energy_model_decision(
                self.view_model["case_path"], selected, self.energy_model_rationale_var.get(),
                self.project_root / "output" / "gui_energy_model_assessments",
                self.project_root / "schemas" / "masters_energy_model_assessment_v1.schema.json",
                self.project_root / "schemas" / "masters_energy_model_decision_v1.schema.json",
            )
        except Exception as exc:
            messagebox.showerror("无法记录模型选择", str(exc), parent=self)
            return
        decision = result["decision"]
        state = "已确认" if decision["status"] == "confirmed" else "已记录，但仍有阻断项"
        action = "已新建" if result["created"] else "已存在并复用"
        messagebox.showinfo(
            "能量模型选择已记录",
            f"{state}；{action}：\n{result['path']}\n\n这一步不会启动计算。",
            parent=self,
        )

    def _register_candidate_files(self, plan_path: str) -> None:
        selected = filedialog.askopenfilenames(
            title="选择要登记的候选 CIF",
            initialdir=str(self.project_root),
            filetypes=[("CIF crystal structure", "*.cif")],
        )
        if not selected:
            return
        created = 0
        reused = 0
        failures = []
        for path in selected:
            try:
                result = register_candidate(
                    path,
                    plan_path,
                    self.project_root / "output" / "gui_candidates",
                    self.project_root / "schemas" / "masters_candidate_record_v1.schema.json",
                )
            except Exception as exc:
                failures.append(f"{Path(path).name}：{exc}")
                continue
            created += int(result["created"])
            reused += int(not result["created"])
        self.show_page("候选搜索")
        message = f"新登记 {created} 个，复用 {reused} 个。"
        if failures:
            message += "\n\n未登记：\n" + "\n".join(failures[:8])
        messagebox.showinfo("候选登记完成", message, parent=self)

    def _generate_pe_reference_candidates_async(self, plan_path: str) -> None:
        if not self.view_model:
            return
        case_path = self.view_model["case_path"]
        plan = load_json(plan_path)
        destination = self.project_root / "output" / "gui_generated_candidates" / self.view_model["case_id"] / plan["plan_id"]

        def worker() -> None:
            try:
                generated = generate_pe_reference_candidates(
                    case_path,
                    destination,
                    self.project_root / "schemas" / "masters_chain_template_v1.schema.json",
                )
                created = 0
                reused = 0
                failures: list[str] = []
                for item in generated["manifest"]["candidates"]:
                    try:
                        result = register_candidate(
                            item["cif_path"],
                            plan_path,
                            self.project_root / "output" / "gui_candidates",
                            self.project_root / "schemas" / "masters_candidate_record_v1.schema.json",
                            generation_method="pe_reference_rigid_chain_grid",
                            generation_index=int(item["generation_index"]),
                        )
                    except Exception as exc:
                        failures.append(f"{item['candidate_name']}：{exc}")
                        continue
                    created += int(result["created"])
                    reused += int(not result["created"])
            except Exception as exc:
                self.after(0, lambda e=exc: messagebox.showerror("聚乙烯候选生成失败", str(e), parent=self))
                return
            self.after(0, lambda: self._finish_pe_candidate_generation(generated, created, reused, failures))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_pe_candidate_generation(self, generated: dict[str, Any], created: int, reused: int, failures: list[str]) -> None:
        self.show_page("候选搜索")
        message = (
            f"几何候选：{generated['manifest']['candidate_count']} 个\n"
            f"新登记：{created} 个\n复用：{reused} 个\n\n"
            f"生成清单：\n{generated['path']}\n\n"
            "这些结构尚未计算能量，也尚未与实验衍射评分。"
        )
        if failures:
            message += "\n\n登记失败：\n" + "\n".join(failures[:8])
        messagebox.showinfo("聚乙烯参考候选已生成", message, parent=self)

    def _check_lammps_energy_runtime(self) -> None:
        result = probe_lammps_runtime()
        details = (
            f"LAMMPS：{result['executable_path']}\n"
            f"CH.airebo：{result['potential_path']}"
        )
        if result["ok"]:
            messagebox.showinfo("LAMMPS 环境可用", result["message"] + "\n\n" + details, parent=self)
        else:
            messagebox.showerror("LAMMPS 环境不可用", result["message"] + "\n\n" + details, parent=self)

    def _prepare_airebo_energy_async(self) -> None:
        if not self.view_model:
            return

        def worker() -> None:
            try:
                result = prepare_airebo_batch(
                    self.view_model["case_path"],
                    self.project_root / "output" / "gui_candidates",
                    self.project_root / "output" / "gui_energy_batches",
                    self.project_root / "schemas" / "masters_energy_batch_v1.schema.json",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: messagebox.showerror("AIREBO 任务准备失败", str(e), parent=self))
                return
            self.after(0, lambda: self._finish_airebo_preparation(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_airebo_preparation(self, result: dict[str, Any]) -> None:
        self.show_page("候选搜索")
        messagebox.showinfo(
            "AIREBO 任务已准备",
            f"候选数：{len(result['manifest']['candidates'])}\n"
            f"任务清单：\n{result['path']}\n\n"
            "任务尚未运行。请在任务行点击“运行并导入”。",
            parent=self,
        )

    def _run_airebo_energy_async(self, manifest_path: str) -> None:
        if self.running_energy_batch:
            messagebox.showwarning("能量任务正在运行", "请等待当前 AIREBO 任务结束。", parent=self)
            return
        self.running_energy_batch = True
        messagebox.showinfo("AIREBO 已启动", "计算在后台运行；界面可以继续查看。完成后会自动导入能量和松弛结构。", parent=self)

        def worker() -> None:
            try:
                run_airebo_batch(manifest_path)
                result = analyze_airebo_batch(
                    manifest_path,
                    self.project_root / "schemas" / "masters_candidate_record_v1.schema.json",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_airebo_failure(e))
                return
            self.after(0, lambda: self._finish_airebo_run(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_airebo_failure(self, error: Exception) -> None:
        self.running_energy_batch = False
        self.show_page("候选搜索")
        messagebox.showerror("AIREBO 任务失败", str(error), parent=self)

    def _finish_airebo_run(self, result: dict[str, Any]) -> None:
        self.running_energy_batch = False
        self.show_page("候选搜索")
        summary = result["summary"]
        messagebox.showinfo(
            "AIREBO 能量已导入",
            f"完成候选：{summary['candidate_count']}\n"
            f"最低能量：{summary['minimum_energy_per_repeat_ev']:.8f} eV/重复单元\n\n"
            f"汇总文件：\n{result['path']}",
            parent=self,
        )

    def _import_airebo_energy_results(self, manifest_path: str) -> None:
        try:
            result = analyze_airebo_batch(
                manifest_path,
                self.project_root / "schemas" / "masters_candidate_record_v1.schema.json",
            )
        except Exception as exc:
            messagebox.showerror("AIREBO 结果导入失败", str(exc), parent=self)
            return
        self._finish_airebo_run(result)

    def _score_candidate_diffraction_async(self) -> None:
        if not self.view_model:
            return
        display = self.diffraction_dataset_var.get()
        dataset_id = self.diffraction_dataset_choices.get(display, display)

        def worker() -> None:
            try:
                result = score_candidate_reflections(
                    self.view_model["case_path"],
                    self.project_root / "output" / "gui_candidates",
                    self.project_root / "output" / "gui_diffraction_batches",
                    self.project_root / "schemas" / "masters_candidate_record_v1.schema.json",
                    self.project_root / "schemas" / "masters_diffraction_batch_v1.schema.json",
                    dataset_id=dataset_id,
                )
            except Exception as exc:
                self.after(0, lambda e=exc: messagebox.showerror("候选衍射评分失败", str(e), parent=self))
                return
            self.after(0, lambda: self._finish_candidate_diffraction(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_candidate_diffraction(self, result: dict[str, Any]) -> None:
        self.show_page("候选搜索")
        batch = result["batch"]
        best = batch["results"][0]
        messagebox.showinfo(
            "衍射评分与 Pareto 更新完成",
            f"完成候选：{len(batch['results'])}\n"
            f"最佳衍射失配：{best['diffraction_mismatch']:.6f}\n"
            f"参与 Pareto：{batch['pareto_summary']['pareto_ranked']}\n"
            f"Pareto 保留：{batch['pareto_summary']['pareto_retained']}\n\n"
            f"批处理记录：\n{result['path']}",
            parent=self,
        )

    def _edit_candidate_metrics(self, record_path: str) -> None:
        energy = simpledialog.askfloat("候选能量", "输入每个重复单元的能量（eV）：", parent=self)
        if energy is None:
            return
        diffraction = simpledialog.askfloat("衍射误差", "输入衍射失配指标（越小越好，必须 ≥ 0）：", minvalue=0.0, parent=self)
        if diffraction is None:
            return
        density = simpledialog.askfloat("密度（可选）", "输入密度 g/cm³；不填写可取消此窗口：", minvalue=0.000001, parent=self)
        try:
            update_candidate_metrics(record_path, energy_per_repeat_ev=energy, diffraction_mismatch=diffraction, density_g_cm3=density)
        except Exception as exc:
            messagebox.showerror("无法保存指标", str(exc), parent=self)
            return
        self.show_page("候选搜索")

    def _screen_registered_candidates(self) -> None:
        if not self.view_model:
            return
        try:
            result = screen_candidates(self.view_model["case_id"], self.project_root / "output" / "gui_candidates")
        except Exception as exc:
            messagebox.showerror("候选初筛失败", str(exc), parent=self)
            return
        self.show_page("候选搜索")
        summary = result["summary"]
        messagebox.showinfo(
            "候选初筛完成",
            f"输入候选：{summary['input_candidates']}\n去重组：{summary['duplicate_groups']}\n参与 Pareto：{summary['pareto_ranked']}\nPareto 保留：{summary['pareto_retained']}\n\n未同时具备能量和衍射指标的候选保持 unranked。",
            parent=self,
        )

    def _page_stages(self, parent: tk.Widget) -> None:
        vm = self.view_model
        if not vm:
            self._empty(parent)
            return
        self._workflow_page_intro(
            parent, "结构优化", "5. 结构优化",
            "每个阶段保留独立结构；完成后重新计算衍射匹配，并检查空间群、周期连接和收敛。",
            "实验结构基线 · S0，或候选的上一阶段结构",
            "运行环境、收敛、受力、空间群、周期连接与衍射回算",
            "原子优化 · S1 与晶胞优化 · S2a/S2b",
        )
        self._terminology_help(parent, ("DFT", "S1", "S2a", "S2b", "截断能", "k 点"))
        tools = self._collapsible_section(parent, "计算运行环境（按需检查）", "只读检查实际安装情况；xTB 用于低成本试算，QE 用于正式 S1/S2。", expanded=False)
        qe_row = tk.Frame(tools, bg=PANEL)
        qe_row.pack(fill="x", pady=2)
        self.runtime_label = tk.Label(
            qe_row,
            text=(self.runtime_result or {}).get("message", "尚未检查运行环境"),
            font=("Microsoft YaHei UI", 10, "bold"),
            fg=GREEN if (self.runtime_result or {}).get("ok") else MUTED,
            bg=PANEL,
        )
        self.runtime_label.pack(side="left", fill="x", expand=True)
        tk.Button(
            qe_row,
            text="检查 QE 环境",
            command=self._check_runtime_async,
            font=("Microsoft YaHei UI", 9, "bold"),
            bg=BLUE_SOFT,
            fg=BLUE,
            relief="flat",
            padx=13,
            pady=7,
            cursor="hand2",
        ).pack(side="right")
        xtb_row = tk.Frame(tools, bg=PANEL)
        xtb_row.pack(fill="x", pady=2)
        self.xtb_runtime_label = tk.Label(
            xtb_row,
            text=(self.xtb_runtime_result or {}).get("message", "尚未检查 xTB 环境"),
            font=("Microsoft YaHei UI", 10, "bold"),
            fg=GREEN if (self.xtb_runtime_result or {}).get("ok") else MUTED,
            bg=PANEL,
        )
        self.xtb_runtime_label.pack(side="left", fill="x", expand=True)
        tk.Button(
            xtb_row,
            text="检查 xTB 环境",
            command=self._check_xtb_runtime_async,
            font=("Microsoft YaHei UI", 9, "bold"), bg=BLUE_SOFT, fg=BLUE,
            relief="flat", padx=13, pady=7, cursor="hand2",
        ).pack(side="right")

        setup_root = self.project_root / "output" / "gui_compute_setups"
        setup_records = discover_compute_setups(vm["case_id"], setup_root)
        setup_body = self._collapsible_section(
            parent,
            "一般有机聚合物计算准备（高级）",
            "扫描所需元素和本机 UPF，建立赝势选择、截断能与 k 点收敛测试计划；扫描到文件不等于已完成科学选择。",
            expanded=bool(setup_records),
        )
        setup_controls = tk.Frame(setup_body, bg=PANEL)
        setup_controls.pack(fill="x", pady=(0, 7))
        self._tech_button(
            setup_controls, "检查并生成校准准备计划", self._prepare_compute_setup_async,
        ).pack(side="left")
        tk.Label(
            setup_controls,
            text="仅执行环境与文件检查，不启动 xTB 或 QE 计算。",
            font=("Microsoft YaHei UI", 8), fg=MUTED, bg=PANEL,
        ).pack(side="left", padx=10)
        if not setup_records:
            tk.Label(
                setup_body, text="尚无准备记录。点击上方按钮后，程序会列出每种元素的 UPF 覆盖与阻断项。",
                font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL,
            ).pack(anchor="w")
        else:
            latest_setup = setup_records[0]
            setup = latest_setup["setup"]
            summary = tk.Frame(setup_body, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
            summary.pack(fill="x", pady=3)
            setup_color = GREEN if setup["status"] == "ready_for_calibration" else AMBER
            tk.Label(
                summary, text="可进入校准" if setup["status"] == "ready_for_calibration" else "存在阻断项",
                width=14, font=("Microsoft YaHei UI", 9, "bold"), fg=setup_color, bg=SURFACE,
            ).pack(side="left", padx=9, pady=9)
            tk.Label(
                summary,
                text="元素 " + "、".join(setup["chemical_scope"]["elements"]),
                width=22, anchor="w", font=("Microsoft YaHei UI", 9), fg=INK, bg=SURFACE,
            ).pack(side="left")
            tk.Label(
                summary,
                text=(f"QE {'可用' if setup['runtime']['qe']['ok'] else '不可用'}  ·  "
                      f"xTB {'可用' if setup['runtime']['xtb']['ok'] else '不可用'}"),
                width=24, anchor="w", font=("Microsoft YaHei UI", 9), fg=CYAN, bg=SURFACE,
            ).pack(side="left")
            pseudo_text = "  ".join(
                f"{item['element']}:{item['status']}" for item in setup["qe_calibration"]["required_elements"]
            )
            tk.Label(
                summary, text=pseudo_text, font=("Consolas", 8), fg=MUTED, bg=SURFACE,
            ).pack(side="left", fill="x", expand=True)
            blockers = setup["blocking_conditions"]
            tk.Label(
                setup_body,
                text=("阻断项：" + "；".join(blockers)) if blockers else
                     "UPF 候选覆盖了全部元素；下一步仍需逐个确认赝势并生成截断能测试。",
                font=("Microsoft YaHei UI", 8, "bold"), fg=RED if blockers else GREEN,
                bg=PANEL, wraplength=850, justify="left",
            ).pack(anchor="w", pady=(5, 0))
            grids = setup["qe_calibration"]["kpoint_plan"]["candidates"]
            grid_text = "  →  ".join("×".join(str(value) for value in item["grid"]) for item in grids)
            tk.Label(
                setup_body, text="初始 k 点测试组：" + grid_text + "（必须以实际收敛结果选择）",
                font=("Microsoft YaHei UI", 8), fg=MUTED, bg=PANEL,
            ).pack(anchor="w", pady=(4, 0))
            if not blockers:
                self._render_upf_selection_panel(setup_body, latest_setup, vm)

        candidate_root = self.project_root / "output" / "gui_candidates"
        candidate_records = discover_candidates(vm["case_id"], candidate_root)
        retained = [
            item for item in candidate_records
            if item["record"].get("selection", {}).get("pareto_status") == "pareto"
            and item["record"].get("selection", {}).get("retention_status") == "retained_for_s0_s1_s2"
        ]
        queue_root = self.project_root / "output" / "gui_candidate_stage_queues"
        queues = discover_candidate_stage_queues(vm["case_id"], queue_root)
        candidate_body = self._section(
            parent,
            "搜索候选的独立优化队列",
            "所有 Pareto 保留候选分别冻结 S0，并按 S1 → S2a → S2b 的父子关系推进；不会读取文献结构替换候选坐标。",
        )
        queue_controls = tk.Frame(candidate_body, bg=PANEL)
        queue_controls.pack(fill="x", pady=(0, 8))
        if retained and not queues:
            self._tech_button(
                queue_controls,
                f"建立候选优化队列（{len(retained)} 个）",
                self._prepare_candidate_queue_async,
                primary=True,
            ).pack(side="left")
            tk.Label(
                queue_controls,
                text="S0 自动冻结；S1 仅为通过周期拓扑与赝势检查的候选生成。",
                font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL,
            ).pack(side="left", padx=10)
        elif queues:
            tk.Label(
                queue_controls,
                text="候选优化队列已经建立，请使用下方队列进度区继续。",
                font=(FONT_UI, 9), fg=CYAN, bg=PANEL,
            ).pack(anchor="w")
        elif candidate_records:
            self._unavailable_action(
                queue_controls, "建立候选优化队列",
                "尚无 Pareto 保留候选；请先完成快速能量、衍射评分和 Pareto 初筛。",
            ).pack(fill="x")
        else:
            tk.Label(
                queue_controls, text="当前任务没有搜索候选；已知坐标路线可直接使用下方阶段链。",
                font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL,
            ).pack(anchor="w")
        if queues:
            latest = queues[0]
            progress = candidate_queue_progress(latest["path"])
            tk.Label(
                candidate_body,
                text=f"队列 {latest['queue']['queue_id']} · {latest['queue']['candidate_count']} 个候选",
                font=("Consolas", 9, "bold"), fg=CYAN, bg=PANEL,
            ).pack(anchor="w", pady=(2, 5))
            progress_row = tk.Frame(candidate_body, bg=PANEL)
            progress_row.pack(fill="x", pady=(0, 7))
            ttk.Progressbar(
                progress_row, maximum=100, value=progress["percent"], mode="determinate",
            ).pack(side="left", fill="x", expand=True, padx=(0, 10))
            tk.Label(
                progress_row,
                text=(
                    f"{progress['completed_stage_units']}/{progress['total_stage_units']} 阶段单元 · "
                    f"S1 {progress['completed_by_stage']['S1']}/{progress['candidate_count']} · "
                    f"S2a {progress['completed_by_stage']['S2a']}/{progress['candidate_count']} · "
                    f"S2b {progress['completed_by_stage']['S2b']}/{progress['candidate_count']}"
                ),
                font=("Consolas", 8), fg=MUTED, bg=PANEL,
            ).pack(side="left")
            if self.candidate_batch_active and self.candidate_batch_queue_path == latest["path"]:
                self._tech_button(
                    progress_row, "当前任务后暂停", self._request_candidate_batch_stop,
                ).pack(side="right", padx=(10, 0))
            else:
                next_action = next_candidate_queue_action(latest["path"])
                if next_action["kind"] not in {"complete", "blocked"}:
                    self._tech_button(
                        progress_row, "自动顺序执行", lambda p=latest["path"]: self._start_candidate_batch(p), primary=True,
                    ).pack(side="right", padx=(10, 0))
                elif next_action["kind"] == "complete":
                    tk.Label(progress_row, text="✓ 队列完成", font=("Microsoft YaHei UI", 9, "bold"), fg=GREEN, bg=PANEL).pack(side="right", padx=10)
                else:
                    tk.Label(progress_row, text="需要处理阻断项", font=("Microsoft YaHei UI", 9, "bold"), fg=AMBER, bg=PANEL).pack(side="right", padx=10)
            for entry in latest["queue"]["candidates"]:
                row = tk.Frame(candidate_body, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
                row.pack(fill="x", pady=3)
                tk.Label(
                    row, text=entry["candidate_id"][-18:], width=20, anchor="w",
                    font=("Consolas", 8, "bold"), fg=BLUE, bg=SURFACE,
                ).pack(side="left", padx=9, pady=8)
                stage_text = "  ".join(
                    f"{name}:{entry['stages'][name]['status']}" for name in ("S0", "S1", "S2a", "S2b")
                )
                tk.Label(
                    row, text=stage_text, font=("Consolas", 8), fg=MUTED, bg=SURFACE,
                ).pack(side="left", fill="x", expand=True)
                action_added = False
                for stage_name in ("S1", "S2a", "S2b"):
                    stage_state = entry["stages"][stage_name]
                    manifest_path = stage_state.get("manifest_path")
                    if manifest_path:
                        task = task_from_manifest(manifest_path)
                        if task["status"] == "ready":
                            self._tech_button(
                                row, f"启动 {stage_name}", lambda t=task: self._start_task_async(t),
                            ).pack(side="right", padx=5)
                            action_added = True
                            break
                        if task["status"] == "analysis_ready":
                            self._tech_button(
                                row, f"分析 {stage_name}", lambda t=task: self._analyze_task_async(t),
                            ).pack(side="right", padx=5)
                            action_added = True
                            break
                    if stage_name == "S2a" and entry["stages"]["S1"]["status"] == "complete" and stage_state["status"] == "blocked":
                        self._tech_button(
                            row, "生成 S2a 输入",
                            lambda q=latest["path"], c=entry["candidate_id"]: self._advance_candidate_stage_async(q, c, "S2a"),
                        ).pack(side="right", padx=5)
                        action_added = True
                        break
                    if stage_name == "S2b" and entry["stages"]["S2a"]["status"] == "complete" and stage_state["status"] == "blocked":
                        self._tech_button(
                            row, "生成 S2b 输入",
                            lambda q=latest["path"], c=entry["candidate_id"]: self._advance_candidate_stage_async(q, c, "S2b"),
                        ).pack(side="right", padx=5)
                        action_added = True
                        break
                if not action_added and all(entry["stages"][name]["status"] == "complete" for name in ("S1", "S2a", "S2b")):
                    tk.Label(row, text="✓ 四阶段完成", font=("Microsoft YaHei UI", 8, "bold"), fg=GREEN, bg=SURFACE).pack(side="right", padx=9)

        body = self._section(parent, "S0 → S1 → S2a → S2b", "每个按钮都读取输入清单；已有输出时不会再次运行或覆盖。")
        stage_primary_used = bool(queues or (retained and not queues))
        for idx, stage in enumerate(vm["stages"]):
            complete = stage["status"].startswith("complete")
            color = GREEN if complete else MUTED
            soft = GREEN_SOFT if complete else SURFACE
            row = tk.Frame(body, bg=soft, highlightbackground=GREEN if complete else BORDER, highlightthickness=1)
            row.pack(fill="x", pady=5)
            marker = tk.Frame(row, bg=GREEN if complete else MUTED, width=44)
            marker.pack(side="left", fill="y")
            marker.pack_propagate(False)
            tk.Label(marker, text="✓" if complete else str(idx + 1), font=("Segoe UI", 13, "bold"), fg="white", bg=marker["bg"]).pack(expand=True)
            name = tk.Frame(row, bg=soft)
            name.pack(side="left", fill="x", expand=True)
            tk.Label(name, text=f"{stage['label']} · {stage['stage']}", font=(FONT_UI, 11, "bold"), fg=INK, bg=soft).pack(anchor="w")
            metrics = ""
            if stage["r1"] is not None:
                metrics = f"R1={stage['r1']:.4f}    晶胞=({stage['a']:.4f}, {stage['b']:.4f}, {stage['c']:.4f}) Å"
                if stage["energy_Ry"] is not None:
                    metrics += f"    能量={stage['energy_Ry']:.6f} Ry"
            tk.Label(name, text=metrics or "尚无结果记录", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=soft).pack(anchor="w", pady=(3, 0))
            task = vm.get("tasks", {}).get(stage["stage"])
            workflow = vm.get("workflow", {})
            manifest_key = {"S1": "s1_manifest", "S2a": "s2a_manifest", "S2b": "s2b_manifest"}.get(stage["stage"])
            local_manifest = workflow.get(manifest_key) if manifest_key else None
            status_text = stage["status_label"]
            if stage["stage"] in {"S1", "S2a", "S2b"} and complete and workflow.get("s0_record") and not local_manifest:
                status_text = "历史结果"
            tk.Label(row, text=status_text, font=("Microsoft YaHei UI", 9, "bold"), fg=color, bg=soft, padx=14).pack(side="right")
            local_s1_task = vm.get("tasks", {}).get("S1")
            local_s2a_task = vm.get("tasks", {}).get("S2a")
            local_s1_complete = bool(
                workflow.get("s1_manifest") and local_s1_task
                and Path(local_s1_task["manifest_path"]).resolve() == Path(workflow["s1_manifest"]).resolve()
                and local_s1_task["status"] == "complete"
            )
            local_s2a_complete = bool(
                workflow.get("s2a_manifest") and local_s2a_task
                and Path(local_s2a_task["manifest_path"]).resolve() == Path(workflow["s2a_manifest"]).resolve()
                and local_s2a_task["status"] == "complete"
            )
            if stage["stage"] == "S1" and workflow.get("s0_record") and not local_manifest:
                self._tech_button(
                    row, "按当前 DFT 基线生成 S1",
                    lambda p=workflow["s0_record"]: self._prepare_dft_input_async("S1", p),
                    primary=not stage_primary_used,
                ).pack(side="right", padx=6)
                stage_primary_used = True
                if task and task["status"] == "complete":
                    tk.Label(
                        row, text="旧结果已保留", font=("Microsoft YaHei UI", 8),
                        fg=MUTED, bg=soft, padx=8,
                    ).pack(side="right")
            elif stage["stage"] == "S2a" and local_s1_complete and not local_manifest:
                self._tech_button(
                    row, "生成新的 S2a 输入",
                    lambda p=local_s1_task["record"]: self._prepare_dft_input_async("S2a", p),
                    primary=not stage_primary_used,
                ).pack(side="right", padx=6)
                stage_primary_used = True
            elif stage["stage"] == "S2b" and local_s2a_complete and not local_manifest:
                self._tech_button(
                    row, "生成新的 S2b 输入",
                    lambda p=local_s2a_task["record"]: self._prepare_dft_input_async("S2b", p),
                    primary=not stage_primary_used,
                ).pack(side="right", padx=6)
                stage_primary_used = True
            elif task:
                if task["status"] == "complete":
                    tk.Button(
                        row, text="查看输出", command=lambda t=task: self._show_task_output(t),
                        relief="flat", bg=PANEL, fg=BLUE, padx=9, pady=5, cursor="hand2",
                    ).pack(side="right", padx=3)
                elif task["status"] == "ready":
                    self._tech_button(
                        row, "启动计算", lambda t=task: self._start_task_async(t),
                        primary=not stage_primary_used,
                    ).pack(side="right", padx=3)
                    stage_primary_used = True
                    self._tech_button(
                        row, "运行前检查", lambda t=task: self._preflight_async(t), role="tertiary",
                    ).pack(side="right", padx=3)
                elif task["status"] == "analysis_ready":
                    self._tech_button(
                        row, "分析计算结果", lambda t=task: self._analyze_task_async(t),
                        primary=not stage_primary_used,
                    ).pack(side="right", padx=3)
                    stage_primary_used = True
                else:
                    tk.Label(row, text=task["status_label"], font=("Microsoft YaHei UI", 8), fg=AMBER, bg=soft, padx=8).pack(side="right")
            elif stage["stage"] == "S1" and workflow.get("s0_record"):
                self._tech_button(
                    row, "生成 S1 输入",
                    lambda p=workflow["s0_record"]: self._prepare_dft_input_async("S1", p),
                    primary=not stage_primary_used,
                ).pack(side="right", padx=6)
                stage_primary_used = True
            elif stage["stage"] == "S2a" and vm.get("tasks", {}).get("S1", {}).get("status") == "complete":
                self._tech_button(
                    row, "生成 S2a 输入",
                    lambda p=vm["tasks"]["S1"]["record"]: self._prepare_dft_input_async("S2a", p),
                    primary=not stage_primary_used,
                ).pack(side="right", padx=6)
                stage_primary_used = True
            elif stage["stage"] == "S2b" and vm.get("tasks", {}).get("S2a", {}).get("status") == "complete":
                self._tech_button(
                    row, "生成 S2b 输入",
                    lambda p=vm["tasks"]["S2a"]["record"]: self._prepare_dft_input_async("S2b", p),
                    primary=not stage_primary_used,
                ).pack(side="right", padx=6)
                stage_primary_used = True

        next_body = self._section(parent, "当前记录给出的下一步")
        if all(stage["status"].startswith("complete") for stage in vm["stages"]):
            tk.Label(next_body, text="✓ 已知坐标路线的 S0、S1、S2a、S2b 已贯通。下一项是选择用于性质计算的结构并记录选择理由。", font=("Microsoft YaHei UI", 10, "bold"), fg=GREEN, bg=PANEL, wraplength=850, justify="left").pack(anchor="w")
        else:
            for step in vm["next_steps"]:
                tk.Label(next_body, text=f"• {step}", font=("Microsoft YaHei UI", 10), fg=INK, bg=PANEL, wraplength=850, justify="left").pack(anchor="w", pady=2)

        console = self._collapsible_section(parent, "任务日志（按需展开）", "环境检查、运行前检查和 QE 输出会显示在这里。", expanded=False)
        self.task_console = tk.Text(
            console,
            height=10,
            bg="#02070D",
            fg="#BFEFFF",
            insertbackground="white",
            font=("Consolas", 9),
            relief="flat",
            padx=10,
            pady=9,
            wrap="word",
        )
        self.task_console.pack(fill="x")
        self._console("任务控制器就绪。已完成的阶段只能查看，不能从界面覆盖运行。\n")

    def _render_upf_selection_panel(
        self, parent: tk.Widget, latest_setup: dict[str, Any], vm: dict[str, Any],
    ) -> None:
        setup = latest_setup["setup"]
        setup_path = latest_setup["path"]
        self.upf_current_setup_path = setup_path
        self.upf_choice_vars = {}
        self.upf_confirm_vars = {}
        self.upf_metadata_labels = {}
        self.upf_confirm_widgets = {}

        separator = tk.Frame(parent, bg=BORDER_SUBTLE, height=1)
        separator.pack(fill="x", pady=(12, 10))
        tk.Label(
            parent, text="逐元素确认赝势文件", font=(FONT_UI, 10, "bold"), fg=INK, bg=PANEL,
        ).pack(anchor="w")
        tk.Label(
            parent,
            text="每一行都要选择一个具体 UPF。读取后核对元素、泛函、赝势类型与两种建议截断能，再勾选“已核对”。",
            font=(FONT_UI, 8), fg=MUTED, bg=PANEL, wraplength=900, justify="left",
        ).pack(anchor="w", pady=(2, 8))

        table = tk.Frame(parent, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        table.pack(fill="x")
        headings = (("元素", 7), ("具体 UPF 文件", 36), ("读取到的元数据", 58), ("人工确认", 12))
        header = tk.Frame(table, bg=SURFACE_ELEVATED)
        header.pack(fill="x")
        for text_value, width in headings:
            tk.Label(
                header, text=text_value, width=width, anchor="w", font=(FONT_UI, 8, "bold"),
                fg=TEXT_SECONDARY, bg=SURFACE_ELEVATED,
            ).pack(side="left", padx=6, pady=7)

        pending_rows = {}
        if self.pending_upf_review and self.pending_upf_review.get("setup_path") == str(Path(setup_path).resolve()):
            pending_rows = {row["element"]: row for row in self.pending_upf_review.get("elements", [])}
        for assignment in setup["qe_calibration"]["required_elements"]:
            element = assignment["element"]
            candidates = [item["filename"] for item in assignment.get("candidates", [])]
            previous = pending_rows.get(element, {}).get("selected_file", {}).get("filename")
            initial = previous if previous in candidates else (candidates[0] if len(candidates) == 1 else "")
            choice = tk.StringVar(value=initial)
            confirmed = tk.BooleanVar(value=False)
            self.upf_choice_vars[element] = choice
            self.upf_confirm_vars[element] = confirmed
            row = tk.Frame(table, bg=PANEL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
            row.pack(fill="x")
            tk.Label(row, text=element, width=7, anchor="w", font=(FONT_LATIN, 10, "bold"), fg=BLUE_DARK, bg=PANEL).pack(side="left", padx=6, pady=9)
            combo = ttk.Combobox(row, textvariable=choice, values=candidates, state="readonly", width=34)
            combo.pack(side="left", padx=6, pady=7)
            combo.bind("<<ComboboxSelected>>", lambda _event: self._invalidate_upf_review())
            metadata_label = tk.Label(
                row, text="尚未读取", width=58, anchor="w", font=(FONT_UI, 8), fg=MUTED,
                bg=PANEL, wraplength=500, justify="left",
            )
            metadata_label.pack(side="left", fill="x", expand=True, padx=6, pady=7)
            check = tk.Checkbutton(
                row, text="已核对", variable=confirmed, state="disabled", font=(FONT_UI, 8, "bold"),
                fg=GREEN, activeforeground=GREEN, bg=PANEL, activebackground=PANEL,
                selectcolor=SURFACE, takefocus=True,
            )
            check.pack(side="left", padx=8, pady=7)
            self.upf_metadata_labels[element] = metadata_label
            self.upf_confirm_widgets[element] = check

        actions = tk.Frame(parent, bg=PANEL)
        actions.pack(fill="x", pady=(9, 0))
        self._tech_button(actions, "1 读取所选 UPF 元数据", self._inspect_selected_upfs_async).pack(side="left")
        self._tech_button(actions, "2 确认并生成截断能测试输入", self._confirm_upfs_and_generate_async).pack(side="left", padx=8)
        self.upf_consistency_label = tk.Label(
            actions, text="等待读取", font=(FONT_UI, 8, "bold"), fg=MUTED, bg=PANEL,
        )
        self.upf_consistency_label.pack(side="left", padx=8)
        if pending_rows:
            self._display_upf_review(self.pending_upf_review, announce=False)

        selections = discover_upf_selections(vm["case_id"], self.project_root / "output" / "gui_upf_selections")
        plans = discover_cutoff_plans(vm["case_id"], self.project_root / "output" / "gui_cutoff_tests")
        if plans:
            latest_plan = plans[0]["plan"]
            points = latest_plan["cutoff_series"]["points"]
            series = "  →  ".join(f"{point['ecutwfc_Ry']}/{point['ecutrho_Ry']} Ry" for point in points)
            tk.Label(
                parent, text="已生成测试组：" + series,
                font=(FONT_UI, 8, "bold"), fg=GREEN, bg=PANEL, wraplength=900, justify="left",
            ).pack(anchor="w", pady=(8, 0))
            tk.Label(
                parent, text="输入目录：" + str(Path(plans[0]["path"]).parent),
                font=(FONT_MONO, 8), fg=MUTED, bg=PANEL, wraplength=900, justify="left",
            ).pack(anchor="w", pady=(2, 0))
            cutoff_task = cutoff_task_from_manifest(plans[0]["path"])
            run_row = tk.Frame(parent, bg=PANEL)
            run_row.pack(fill="x", pady=(8, 0))
            tk.Label(
                run_row, text=cutoff_task["status_label"], font=(FONT_UI, 8, "bold"),
                fg=GREEN if cutoff_task["status"] == "complete" else (CYAN if cutoff_task["status"] in {"ready", "analysis_ready"} else AMBER),
                bg=PANEL,
            ).pack(side="left", padx=(0, 10))
            if cutoff_task["status"] == "ready":
                self._tech_button(
                    run_row, "3 运行前检查", lambda task=cutoff_task: self._preflight_cutoff_async(task),
                ).pack(side="left")
                self._tech_button(
                    run_row, "4 运行四组截断能计算", lambda task=cutoff_task: self._start_cutoff_async(task),
                ).pack(side="left", padx=8)
            elif cutoff_task["status"] == "analysis_ready":
                self._tech_button(
                    run_row, "5 分析并判定收敛", lambda task=cutoff_task: self._analyze_cutoff_async(task),
                ).pack(side="left")
            elif cutoff_task["status"] == "output_exists":
                tk.Label(
                    run_row, text="为防覆盖，程序不会重跑。请先检查已有输出。",
                    font=(FONT_UI, 8), fg=RED, bg=PANEL,
                ).pack(side="left")
            threshold_text = (
                f"判据：ΔE≤{DEFAULT_THRESHOLDS['energy_meV_per_atom']:g} meV/atom，"
                f"ΔFmax≤{DEFAULT_THRESHOLDS['maximum_force_Ry_per_bohr']:g} Ry/bohr，"
                f"ΔP≤{DEFAULT_THRESHOLDS['pressure_kbar']:g} kbar；均与最高截断能参考比较。"
            )
            tk.Label(
                parent, text=threshold_text, font=(FONT_UI, 8), fg=MUTED, bg=PANEL,
                wraplength=900, justify="left",
            ).pack(anchor="w", pady=(5, 0))
            if cutoff_task["status"] == "complete":
                result = load_json(cutoff_task["result_path"])
                decision = result["decision"]
                recommended = decision.get("recommended")
                decision_text = (
                    f"收敛：推荐 ecutwfc={recommended['ecutwfc_Ry']:g} Ry，ecutrho={recommended['ecutrho_Ry']:g} Ry。"
                    if recommended else "当前范围未证明收敛，需要追加更高截断能测试点。"
                )
                tk.Label(
                    parent, text=decision_text, font=(FONT_UI, 9, "bold"),
                    fg=GREEN if recommended else RED, bg=PANEL,
                ).pack(anchor="w", pady=(7, 0))
                if recommended:
                    self._render_kpoint_convergence_panel(parent, cutoff_task, vm)
        elif selections:
            tk.Label(
                parent, text="已有已确认的 UPF 选择记录，但尚未发现截断能测试输入。",
                font=(FONT_UI, 8, "bold"), fg=AMBER, bg=PANEL,
            ).pack(anchor="w", pady=(8, 0))

    def _render_kpoint_convergence_panel(
        self, parent: tk.Widget, cutoff_task: dict[str, Any], vm: dict[str, Any],
    ) -> None:
        tk.Frame(parent, bg=BORDER_SUBTLE, height=1).pack(fill="x", pady=(12, 9))
        tk.Label(parent, text="k 点收敛测试", font=(FONT_UI, 10, "bold"), fg=INK, bg=PANEL).pack(anchor="w")
        tk.Label(
            parent, text="固定刚刚收敛的截断能和结构，只改变布里渊区采样网格。",
            font=(FONT_UI, 8), fg=MUTED, bg=PANEL,
        ).pack(anchor="w", pady=(2, 7))
        plans = discover_kpoint_plans(vm["case_id"], self.project_root / "output" / "gui_kpoint_tests")
        if not plans:
            self._tech_button(
                parent, "6 使用推荐截断能生成 k 点测试输入",
                lambda path=cutoff_task["result_path"]: self._generate_kpoint_inputs_async(path),
            ).pack(anchor="w")
            return
        plan_record = plans[0]
        plan = plan_record["plan"]
        grid_text = "  →  ".join("×".join(str(value) for value in point["k_grid"]) for point in plan["kpoint_series"]["points"])
        tk.Label(
            parent, text=f"固定截断能 {plan['method']['fixed_ecutwfc_Ry']:g}/{plan['method']['fixed_ecutrho_Ry']:g} Ry；网格 {grid_text}",
            font=(FONT_UI, 8, "bold"), fg=CYAN, bg=PANEL,
        ).pack(anchor="w")
        task = kpoint_task_from_manifest(plan_record["path"])
        row = tk.Frame(parent, bg=PANEL); row.pack(fill="x", pady=(7, 0))
        tk.Label(
            row, text=task["status_label"], font=(FONT_UI, 8, "bold"),
            fg=GREEN if task["status"] == "complete" else (CYAN if task["status"] in {"ready", "analysis_ready"} else AMBER), bg=PANEL,
        ).pack(side="left", padx=(0, 10))
        if task["status"] == "ready":
            self._tech_button(row, "7 运行前检查", lambda t=task: self._preflight_kpoint_async(t)).pack(side="left")
            self._tech_button(row, "8 运行三组 k 点计算", lambda t=task: self._start_kpoint_async(t)).pack(side="left", padx=8)
        elif task["status"] == "analysis_ready":
            self._tech_button(row, "9 分析并判定 k 点收敛", lambda t=task: self._analyze_kpoint_async(t)).pack(side="left")
        elif task["status"] == "output_exists":
            tk.Label(row, text="存在部分输出；为防覆盖，程序不会重跑。", font=(FONT_UI, 8), fg=RED, bg=PANEL).pack(side="left")
        if task["status"] == "complete":
            result = load_json(task["result_path"])
            recommended = result["decision"].get("recommended")
            text_value = (
                "k 点收敛：推荐 " + "×".join(str(value) for value in recommended["k_grid"])
                if recommended else "当前网格范围不足，需要追加更密网格。"
            )
            tk.Label(parent, text=text_value, font=(FONT_UI, 9, "bold"), fg=GREEN if recommended else RED, bg=PANEL).pack(anchor="w", pady=(7, 0))
            if recommended:
                baselines = discover_dft_baselines(vm["case_id"], self.project_root / "output" / "gui_dft_baselines")
                if baselines:
                    baseline = baselines[0]["baseline"]
                    method = baseline["method"]
                    tk.Label(
                        parent,
                        text=(f"DFT 参数基线已冻结：{method['ecutwfc_Ry']:g}/{method['ecutrho_Ry']:g} Ry · "
                              + "×".join(str(value) for value in method["k_grid"]) + " · "
                              + "/".join(item["filename"] for item in baseline["pseudopotentials"])),
                        font=(FONT_UI, 8, "bold"), fg=GREEN, bg=PANEL, wraplength=900, justify="left",
                    ).pack(anchor="w", pady=(6, 0))
                else:
                    self._tech_button(
                        parent, "10 冻结完整 DFT 参数基线",
                        lambda path=task["result_path"]: self._freeze_dft_baseline_async(path),
                    ).pack(anchor="w", pady=(7, 0))

    def _invalidate_upf_review(self) -> None:
        self.pending_upf_review = None
        for element, label in self.upf_metadata_labels.items():
            label.configure(text="选择已改变，请重新读取", fg=AMBER)
            self.upf_confirm_vars[element].set(False)
            self.upf_confirm_widgets[element].configure(state="disabled")
        if self.upf_consistency_label and self.upf_consistency_label.winfo_exists():
            self.upf_consistency_label.configure(text="等待重新读取", fg=AMBER)

    @staticmethod
    def _upf_metadata_text(row: dict[str, Any]) -> str:
        metadata = row["metadata"]
        wfc = metadata.get("suggested_ecutwfc_Ry")
        rho = metadata.get("suggested_ecutrho_Ry")
        wfc_text = f"{wfc:g}" if isinstance(wfc, (int, float)) else "未提供"
        rho_text = f"{rho:g}" if isinstance(rho, (int, float)) else "未提供"
        functional = metadata.get("exchange_correlation") or "泛函未知"
        raw_functional = metadata.get("exchange_correlation_raw")
        functional_text = functional if not raw_functional or raw_functional == functional else f"{functional}（UPF 原文：{raw_functional}）"
        return (
            f"{functional_text} · "
            f"{metadata.get('pseudopotential_type') or '类型未知'} · "
            f"建议 ecutwfc {wfc_text} Ry / ecutrho {rho_text} Ry"
        )

    def _display_upf_review(self, review: dict[str, Any], *, announce: bool = True) -> None:
        ready = review.get("status") == "ready_for_confirmation"
        for row in review.get("elements", []):
            element = row["element"]
            if element not in self.upf_metadata_labels:
                continue
            row_ready = row.get("status") == "ready_for_confirmation" and review.get("functional_consistency") == "pass"
            self.upf_metadata_labels[element].configure(
                text=self._upf_metadata_text(row) if row.get("checks", {}).get("file_read") == "pass" else row.get("message", "读取失败"),
                fg=GREEN if row_ready else RED,
            )
            self.upf_confirm_vars[element].set(False)
            self.upf_confirm_widgets[element].configure(state="normal" if row_ready else "disabled")
        if self.upf_consistency_label and self.upf_consistency_label.winfo_exists():
            functionals = "、".join(review.get("normalized_functionals", [])) or "未知"
            self.upf_consistency_label.configure(
                text=("泛函一致：" + functionals) if ready else ("检查未通过：" + functionals),
                fg=GREEN if ready else RED,
            )
        if announce:
            if ready:
                messagebox.showinfo("UPF 元数据读取完成", "所有元素的 UPF 元数据均已读取，且泛函一致。请逐行核对后勾选。", parent=self)
            else:
                messagebox.showwarning("UPF 检查未通过", "至少一个文件的元数据不完整、元素不匹配，或各文件泛函不一致。请查看红色提示。", parent=self)

    def _inspect_selected_upfs_async(self) -> None:
        if not self.upf_current_setup_path:
            return
        selected = {element: variable.get().strip() for element, variable in self.upf_choice_vars.items()}
        missing = [element for element, filename in selected.items() if not filename]
        if missing:
            messagebox.showwarning("尚未选择完整", "请先为这些元素选择 UPF：" + "、".join(missing), parent=self)
            return
        setup_path = self.upf_current_setup_path
        self._set_activity("running", "读取 UPF 元数据")
        self._console("\n[UPF] 正在读取所选文件的元素、泛函、类型和建议截断能……\n")

        def worker() -> None:
            try:
                result = inspect_upf_selections(setup_path, selected)
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error("UPF 元数据读取", e))
                return
            self.after(0, lambda: self._finish_upf_inspection(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_upf_inspection(self, review: dict[str, Any]) -> None:
        self.pending_upf_review = review
        ok = review.get("status") == "ready_for_confirmation"
        self._set_activity("complete" if ok else "failed", "UPF 元数据读取完成" if ok else "UPF 检查未通过")
        self._display_upf_review(review)
        for row in review.get("elements", []):
            self._console(f"{row['element']} · {self._upf_metadata_text(row)} · {row['message']}\n")

    def _confirm_upfs_and_generate_async(self) -> None:
        if not self.view_model or not self.upf_current_setup_path or not self.pending_upf_review:
            messagebox.showwarning("需要先读取", "请先点击“读取所选 UPF 元数据”。", parent=self)
            return
        selected = {element: variable.get().strip() for element, variable in self.upf_choice_vars.items()}
        reviewed = {row["element"]: row["selected_file"]["filename"] for row in self.pending_upf_review.get("elements", [])}
        if selected != reviewed:
            self._invalidate_upf_review()
            messagebox.showwarning("选择已经改变", "请重新读取 UPF 元数据后再确认。", parent=self)
            return
        confirmed = {element for element, variable in self.upf_confirm_vars.items() if variable.get()}
        missing = sorted(set(selected) - confirmed)
        if missing:
            messagebox.showwarning("尚未逐元素确认", "请核对并勾选这些元素：" + "、".join(missing), parent=self)
            return
        setup_path = self.upf_current_setup_path
        case_path = self.view_model["case_path"]
        self._set_activity("running", "生成截断能测试输入")
        self._console("\n[截断能] 正在保存 UPF 确认记录并生成 QE SCF 测试输入……\n")

        def worker() -> None:
            try:
                saved = save_upf_selection(
                    setup_path, selected, confirmed,
                    self.project_root / "output" / "gui_upf_selections",
                    self.project_root / "schemas" / "masters_upf_selection_v1.schema.json",
                )
                generated = generate_cutoff_convergence_inputs(
                    case_path, saved["path"], self.project_root / "output" / "gui_cutoff_tests",
                    self.project_root / "schemas" / "masters_cutoff_convergence_plan_v1.schema.json",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error("截断能测试输入生成", e))
                return
            self.after(0, lambda: self._finish_cutoff_generation(saved, generated))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_cutoff_generation(self, saved: dict[str, Any], generated: dict[str, Any]) -> None:
        self._set_activity("complete", "截断能测试输入已生成")
        points = generated["plan"]["cutoff_series"]["points"]
        series = "、".join(f"{point['ecutwfc_Ry']}/{point['ecutrho_Ry']} Ry" for point in points)
        self._console(f"UPF 选择记录：{saved['path']}\n截断能计划：{generated['path']}\n测试组：{series}\n")
        if self.loaded_source_path:
            self.load_case(self.loaded_source_path, target_page="结构优化")
        messagebox.showinfo(
            "截断能测试输入已生成",
            f"已保存逐元素 UPF 确认记录，并生成 {len(points)} 个 QE SCF 输入。\n\n"
            f"测试组（ecutwfc/ecutrho）：{series}\n\n目录：\n{generated['folder']}\n\n"
            "当前只生成输入文件，尚未运行 Quantum ESPRESSO。",
            parent=self,
        )

    def _preflight_cutoff_async(self, task: dict[str, Any]) -> None:
        self._set_activity("running", "截断能测试运行前检查")
        self._console("\n[截断能] 正在检查四个输入、输出保护和 QE 环境……\n")

        def worker() -> None:
            report = preflight_cutoff_task(task, runtime=self.runtime_result)
            self.after(0, lambda: self._show_cutoff_preflight(task, report))

        threading.Thread(target=worker, daemon=True).start()

    def _show_cutoff_preflight(self, task: dict[str, Any], report: dict[str, Any]) -> None:
        ok = bool(report.get("ok"))
        self.runtime_result = report.get("runtime") or self.runtime_result
        self._set_activity("complete" if ok else "failed", "截断能测试检查通过" if ok else "截断能测试检查未通过")
        for check in report["checks"]:
            self._console(f"  {'通过' if check['ok'] else '未通过'}  {check['name']}：{check['detail']}\n")
        self._console("运行前检查通过。\n" if ok else "运行前检查未通过，计算没有启动。\n")

    def _start_cutoff_async(self, task: dict[str, Any]) -> None:
        if self.running_process is not None and self.running_process.poll() is None:
            messagebox.showwarning("已有任务运行", "一次只能启动一个本地 QE 任务。", parent=self)
            return
        self._set_activity("running", "准备运行截断能测试")
        self._console("\n[截断能] 启动前重新检查全部条件……\n")

        def worker() -> None:
            report = preflight_cutoff_task(task, runtime=self.runtime_result)
            self.after(0, lambda: self._start_cutoff_after_preflight(task, report))

        threading.Thread(target=worker, daemon=True).start()

    def _start_cutoff_after_preflight(self, task: dict[str, Any], report: dict[str, Any]) -> None:
        self._show_cutoff_preflight(task, report)
        if not report["ok"]:
            return
        try:
            process = start_cutoff_task(task)
        except Exception as exc:
            self._set_activity("failed", "截断能测试启动失败")
            self._console(f"启动失败：{exc}\n")
            messagebox.showerror("启动失败", str(exc), parent=self)
            return
        self.running_process = process
        self.running_task = task
        self._set_activity("running", "四组截断能计算运行中")
        self._console(f"[截断能] 已启动批量计算，进程号 {process.pid}。\n")

        def reader() -> None:
            assert process.stdout is not None
            for line in process.stdout:
                self.task_events.put(("line", line))
            self.task_events.put(("done", process.wait()))

        threading.Thread(target=reader, daemon=True).start()
        self.after(150, self._poll_task_events)

    def _analyze_cutoff_async(self, task: dict[str, Any]) -> None:
        self._set_activity("running", "分析截断能收敛结果")
        self._console("\n[截断能] 正在提取总能、最大原子力、压力和 SCF 迭代次数……\n")

        def worker() -> None:
            try:
                result = analyze_cutoff_convergence(
                    task["manifest_path"],
                    self.project_root / "schemas" / "masters_cutoff_convergence_result_v1.schema.json",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error("截断能结果分析", e))
                return
            self.after(0, lambda: self._finish_cutoff_analysis(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_cutoff_analysis(self, analyzed: dict[str, Any]) -> None:
        result = analyzed["result"]
        recommended = result["decision"].get("recommended")
        if recommended:
            message = (
                f"截断能测试满足当前项目判据。\n\n推荐：\n"
                f"ecutwfc = {recommended['ecutwfc_Ry']:g} Ry\n"
                f"ecutrho = {recommended['ecutrho_Ry']:g} Ry\n\n"
                "下一步将使用这组截断能生成 k 点收敛测试。"
            )
            status_text, activity = "截断能收敛分析完成", "complete"
        else:
            message = "当前四个测试点不足以证明收敛，需要追加更高截断能测试点。"
            status_text, activity = "截断能尚未收敛", "failed"
        self._set_activity(activity, status_text)
        self._console(f"结果记录：{analyzed['path']}\n{message}\n")
        if self.loaded_source_path:
            self.load_case(self.loaded_source_path, target_page="结构优化")
        if recommended:
            messagebox.showinfo("截断能收敛分析完成", message, parent=self)
        else:
            messagebox.showwarning("截断能尚未收敛", message, parent=self)

    def _generate_kpoint_inputs_async(self, cutoff_result_path: str) -> None:
        self._set_activity("running", "生成 k 点收敛测试输入")
        self._console("\n[k 点] 正在固定推荐截断能并生成粗、中、细三组网格输入……\n")

        def worker() -> None:
            try:
                result = generate_kpoint_convergence_inputs(
                    cutoff_result_path, self.project_root / "output" / "gui_kpoint_tests",
                    self.project_root / "schemas" / "masters_kpoint_convergence_plan_v1.schema.json",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error("k 点测试输入生成", e))
                return
            self.after(0, lambda: self._finish_kpoint_generation(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_kpoint_generation(self, generated: dict[str, Any]) -> None:
        plan = generated["plan"]
        grids = "、".join("×".join(str(value) for value in point["k_grid"]) for point in plan["kpoint_series"]["points"])
        self._set_activity("complete", "k 点测试输入已生成")
        self._console(f"k 点计划：{generated['path']}\n网格：{grids}\n")
        if self.loaded_source_path:
            self.load_case(self.loaded_source_path, target_page="结构优化")
        messagebox.showinfo(
            "k 点测试输入已生成",
            f"固定截断能：{plan['method']['fixed_ecutwfc_Ry']:g}/{plan['method']['fixed_ecutrho_Ry']:g} Ry\n"
            f"测试网格：{grids}\n\n目录：\n{generated['folder']}\n\n当前只生成输入，尚未运行 QE。",
            parent=self,
        )

    def _preflight_kpoint_async(self, task: dict[str, Any]) -> None:
        self._set_activity("running", "k 点测试运行前检查")
        self._console("\n[k 点] 正在检查输入、输出保护和 QE 环境……\n")
        def worker() -> None:
            report = preflight_kpoint_task(task, runtime=self.runtime_result)
            self.after(0, lambda: self._show_kpoint_preflight(report))
        threading.Thread(target=worker, daemon=True).start()

    def _show_kpoint_preflight(self, report: dict[str, Any]) -> None:
        ok = bool(report.get("ok")); self.runtime_result = report.get("runtime") or self.runtime_result
        self._set_activity("complete" if ok else "failed", "k 点测试检查通过" if ok else "k 点测试检查未通过")
        for check in report["checks"]:
            self._console(f"  {'通过' if check['ok'] else '未通过'}  {check['name']}：{check['detail']}\n")
        self._console("运行前检查通过。\n" if ok else "运行前检查未通过，计算没有启动。\n")

    def _start_kpoint_async(self, task: dict[str, Any]) -> None:
        if self.running_process is not None and self.running_process.poll() is None:
            messagebox.showwarning("已有任务运行", "一次只能启动一个本地 QE 任务。", parent=self); return
        self._set_activity("running", "准备运行 k 点测试")
        def worker() -> None:
            report = preflight_kpoint_task(task, runtime=self.runtime_result)
            self.after(0, lambda: self._start_kpoint_after_preflight(task, report))
        threading.Thread(target=worker, daemon=True).start()

    def _start_kpoint_after_preflight(self, task: dict[str, Any], report: dict[str, Any]) -> None:
        self._show_kpoint_preflight(report)
        if not report["ok"]: return
        try:
            process = start_kpoint_task(task)
        except Exception as exc:
            self._set_activity("failed", "k 点测试启动失败"); self._console(f"启动失败：{exc}\n")
            messagebox.showerror("启动失败", str(exc), parent=self); return
        self.running_process, self.running_task = process, task
        self._set_activity("running", "三组 k 点计算运行中")
        self._console(f"[k 点] 已启动批量计算，进程号 {process.pid}。\n")
        def reader() -> None:
            assert process.stdout is not None
            for line in process.stdout: self.task_events.put(("line", line))
            self.task_events.put(("done", process.wait()))
        threading.Thread(target=reader, daemon=True).start(); self.after(150, self._poll_task_events)

    def _analyze_kpoint_async(self, task: dict[str, Any]) -> None:
        self._set_activity("running", "分析 k 点收敛结果")
        self._console("\n[k 点] 正在提取三组结果并与最密网格比较……\n")
        def worker() -> None:
            try:
                result = analyze_kpoint_convergence(task["manifest_path"], self.project_root / "schemas" / "masters_kpoint_convergence_result_v1.schema.json")
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error("k 点结果分析", e)); return
            self.after(0, lambda: self._finish_kpoint_analysis(result))
        threading.Thread(target=worker, daemon=True).start()

    def _finish_kpoint_analysis(self, analyzed: dict[str, Any]) -> None:
        recommended = analyzed["result"]["decision"].get("recommended")
        if recommended:
            grid = "×".join(str(value) for value in recommended["k_grid"])
            message = f"k 点测试满足当前判据，推荐网格：{grid}。\n\n下一步可冻结完整 DFT 参数并生成正式 S1 输入。"
            self._set_activity("complete", "k 点收敛分析完成")
        else:
            message = "当前三组网格不足以证明收敛，需要追加更密网格。"
            self._set_activity("failed", "k 点尚未收敛")
        self._console(f"结果记录：{analyzed['path']}\n{message}\n")
        if self.loaded_source_path: self.load_case(self.loaded_source_path, target_page="结构优化")
        (messagebox.showinfo if recommended else messagebox.showwarning)("k 点收敛分析", message, parent=self)

    def _freeze_dft_baseline_async(self, kpoint_result_path: str) -> None:
        self._set_activity("running", "冻结 DFT 参数基线")
        self._console("\n[DFT 基线] 正在汇总 UPF、截断能和 k 点收敛证据……\n")
        def worker() -> None:
            try:
                result = freeze_dft_baseline(
                    kpoint_result_path, self.project_root / "output" / "gui_dft_baselines",
                    self.project_root / "schemas" / "masters_dft_baseline_v1.schema.json",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error("DFT 参数基线冻结", e)); return
            self.after(0, lambda: self._finish_dft_baseline(result))
        threading.Thread(target=worker, daemon=True).start()

    def _finish_dft_baseline(self, result: dict[str, Any]) -> None:
        baseline = result["baseline"]; method = baseline["method"]
        grid = "×".join(str(value) for value in method["k_grid"])
        self._set_activity("complete", "DFT 参数基线已冻结")
        self._console(f"DFT 参数基线：{result['path']}\n")
        if self.loaded_source_path: self.load_case(self.loaded_source_path, target_page="结构优化")
        messagebox.showinfo(
            "DFT 参数基线已冻结",
            f"UPF、截断能和 k 点证据已经保存。\n\necutwfc/ecutrho：{method['ecutwfc_Ry']:g}/{method['ecutrho_Ry']:g} Ry\n"
            f"k 点：{grid}\n\n现在可以在 S0→S1→S2 阶段链中生成正式 S1 输入。",
            parent=self,
        )

    def _prepare_dft_input_async(self, stage: str, parent_record: str) -> None:
        assert self.view_model is not None
        confirmed = self.view_model.get("workflow", {}).get("confirmed_case")
        if not confirmed:
            messagebox.showerror("无法生成输入", "请先完成晶体学准备和人工确认。", parent=self)
            return
        baseline_path = None
        if stage == "S1":
            baselines = discover_dft_baselines(self.view_model["case_id"], self.project_root / "output" / "gui_dft_baselines")
            if not baselines:
                messagebox.showerror("缺少 DFT 参数基线", "请先完成 UPF、截断能和 k 点收敛测试，并冻结完整 DFT 参数基线。", parent=self)
                return
            baseline_path = baselines[0]["path"]
        self._workflow_async(
            f"生成 {stage} 输入",
            lambda: prepare_dft_input_step(
                stage,
                confirmed,
                parent_record,
                self.project_root / "output" / "gui_workflows",
                baseline_path,
            ),
            "结构优化",
        )

    def _prepare_candidate_queue_async(self) -> None:
        if not self.view_model:
            return
        case_path = self.view_model["case_path"]
        self._set_activity("running", "建立候选优化队列")

        def worker() -> None:
            try:
                result = prepare_candidate_stage_queue(
                    case_path,
                    self.project_root / "output" / "gui_candidates",
                    self.project_root / "output" / "gui_candidate_stage_queues",
                    self.project_root / "schemas" / "masters_candidate_stage_queue_v1.schema.json",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error("候选队列建立", e))
                return
            self.after(0, lambda: self._finish_candidate_queue(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_candidate_queue(self, result: dict[str, Any]) -> None:
        self._set_activity("complete", "候选优化队列已建立")
        if self.loaded_source_path:
            self.load_case(self.loaded_source_path, target_page="结构优化")
        queue = result["queue"]
        ready = sum(item["stages"]["S1"]["status"] == "ready_to_run" for item in queue["candidates"])
        messagebox.showinfo(
            "候选优化队列已建立",
            f"Pareto 候选：{queue['candidate_count']} 个\nS0 已冻结：{queue['candidate_count']} 个\nS1 可运行：{ready} 个\n\nS2a、S2b 会在父阶段完成并分析后逐级解锁。",
            parent=self,
        )

    def _advance_candidate_stage_async(self, queue_path: str, candidate_id: str, stage: str) -> None:
        self._set_activity("running", f"生成候选 {stage} 输入")

        def worker() -> None:
            try:
                result = advance_candidate_stage(queue_path, candidate_id, stage)
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error(f"生成候选 {stage} 输入", e))
                return
            self.after(0, lambda: self._finish_workflow_action(f"生成候选 {stage} 输入", result, "结构优化"))

        threading.Thread(target=worker, daemon=True).start()

    def _start_candidate_batch(self, queue_path: str) -> None:
        if self.running_process is not None and self.running_process.poll() is None:
            messagebox.showwarning("已有任务运行", "请等待当前 QE 任务结束后再启动候选批处理。", parent=self)
            return
        self.candidate_batch_active = True
        self.candidate_batch_stop_requested = False
        self.candidate_batch_queue_path = queue_path
        write_candidate_batch_state(queue_path, "running", message="用户从图形界面启动自动顺序执行。")
        self._set_activity("running", "候选批处理运行中")
        self._console("\n[候选批处理] 已启动。程序按 S1 全部完成 → S2a 全部完成 → S2b 全部完成的顺序推进。\n")
        self._continue_candidate_batch()

    def _request_candidate_batch_stop(self) -> None:
        self.candidate_batch_stop_requested = True
        self._console("[候选批处理] 已请求暂停；当前 QE 或分析步骤完成后停止，不强制终止进程。\n")

    def _stop_candidate_batch(self, status: str, message: str) -> None:
        queue_path = self.candidate_batch_queue_path
        if queue_path:
            write_candidate_batch_state(queue_path, status, message=message)
        self.candidate_batch_active = False
        self.candidate_batch_stop_requested = False
        activity_status = "complete" if status == "complete" else ("failed" if status in {"failed", "blocked"} else "warning")
        self._set_activity(activity_status, "候选批处理" + ("完成" if status == "complete" else "已停止"))
        self._console(f"[候选批处理] {message}\n")
        if self.loaded_source_path:
            self.load_case(self.loaded_source_path, target_page="结构优化")

    def _continue_candidate_batch(self) -> None:
        if not self.candidate_batch_active or not self.candidate_batch_queue_path:
            return
        if self.candidate_batch_stop_requested:
            self._stop_candidate_batch("paused", "已在安全检查点暂停。")
            return
        try:
            action = next_candidate_queue_action(self.candidate_batch_queue_path)
        except Exception as exc:
            self._stop_candidate_batch("failed", f"无法读取下一动作：{exc}")
            return
        write_candidate_batch_state(self.candidate_batch_queue_path, "running", current_action=action)
        kind = action["kind"]
        if kind == "complete":
            self._stop_candidate_batch("complete", "所有候选的 S0、S1、S2a、S2b 均已完成。")
            return
        if kind == "blocked":
            self._stop_candidate_batch("blocked", f"{action['stage']} · {action['candidate_id']}：{action['reason']}")
            return
        if kind == "prepare":
            self._console(f"[候选批处理] 正在为 {action['candidate_id']} 生成 {action['stage']} 输入……\n")

            def prepare_worker() -> None:
                try:
                    advance_candidate_stage(
                        action["queue_path"], action["candidate_id"], action["stage"]
                    )
                except Exception as exc:
                    self.after(0, lambda e=exc: self._stop_candidate_batch("failed", f"输入生成失败：{e}"))
                    return
                self.after(0, self._continue_candidate_batch)

            threading.Thread(target=prepare_worker, daemon=True).start()
            return
        task = action["task"]
        self._console(f"[候选批处理] {action['candidate_id']} · {action['stage']} · {kind}\n")
        if kind == "analyze":
            self._analyze_task_async(task)
        else:
            self._start_task_async(task)

    def _console(self, text: str, *, clear: bool = False) -> None:
        if self.task_console is None or not self.task_console.winfo_exists():
            return
        if clear:
            self.task_console.delete("1.0", "end")
        self.task_console.insert("end", text)
        self.task_console.see("end")

    def _check_runtime_async(self) -> None:
        self._set_activity("running", "检查 QE 环境")
        self._console("\n[环境检查] 正在检查 WSL、pw.x 和 mpirun……\n")

        def worker() -> None:
            result = probe_qe_runtime()
            self.after(0, lambda: self._finish_runtime_check(result))

        threading.Thread(target=worker, daemon=True).start()

    def _check_xtb_runtime_async(self) -> None:
        self._set_activity("running", "检查 xTB 环境")
        self._console("\n[环境检查] 正在检查 WSL 和 xTB……\n")

        def worker() -> None:
            result = probe_xtb_runtime()
            self.after(0, lambda: self._finish_xtb_runtime_check(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_xtb_runtime_check(self, result: dict[str, Any]) -> None:
        self._set_activity("complete" if result.get("ok") else "failed", "xTB 环境检查完成" if result.get("ok") else "xTB 环境不可用")
        self.xtb_runtime_result = result
        if hasattr(self, "xtb_runtime_label") and self.xtb_runtime_label.winfo_exists():
            self.xtb_runtime_label.configure(text=result["message"], fg=GREEN if result["ok"] else RED)
        self._console(result["message"] + "\n")
        if result.get("version_text"):
            self._console(result["version_text"] + "\n")

    def _prepare_compute_setup_async(self) -> None:
        if not self.view_model:
            return
        case_path = self.view_model["case_path"]
        self._set_activity("running", "生成计算准备计划")
        self._console("\n[计算准备] 正在检查 xTB、QE 和本机 UPF 文件……\n")

        def worker() -> None:
            try:
                result = save_compute_setup(
                    case_path,
                    self.project_root / "output" / "gui_compute_setups",
                    self.project_root / "schemas" / "masters_compute_setup_v1.schema.json",
                    xtb_runtime=self.xtb_runtime_result,
                    qe_runtime=self.runtime_result,
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_workflow_error("计算准备计划", e))
                return
            self.after(0, lambda: self._finish_compute_setup(result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_compute_setup(self, result: dict[str, Any]) -> None:
        self._set_activity("complete", "计算准备检查完成")
        setup = result["setup"]
        self.xtb_runtime_result = setup["runtime"]["xtb"]
        self.runtime_result = setup["runtime"]["qe"]
        if self.loaded_source_path:
            self.load_case(self.loaded_source_path, target_page="结构优化")
        action = "已新建" if result["created"] else "已存在并复用"
        state = "可进入赝势选择与收敛测试" if setup["status"] == "ready_for_calibration" else "仍有阻断项"
        messagebox.showinfo(
            "计算准备检查完成",
            f"{state}；{action}：\n{result['path']}\n\n本操作没有启动任何能量计算。",
            parent=self,
        )

    def _finish_runtime_check(self, result: dict[str, Any]) -> None:
        self._set_activity("complete" if result.get("ok") else "failed", "QE 环境检查完成" if result.get("ok") else "QE 环境不可用")
        self.runtime_result = result
        if hasattr(self, "runtime_label") and self.runtime_label.winfo_exists():
            self.runtime_label.configure(text=result["message"], fg=GREEN if result["ok"] else RED)
        self._console(result["message"] + "\n")
        if result.get("details"):
            self._console(result["details"] + "\n")

    def _preflight_async(self, task: dict[str, Any]) -> None:
        self._set_activity("running", f"{task['stage']} 运行前检查")
        self._console(f"\n[{task['stage']}] 正在执行运行前检查……\n")

        def worker() -> None:
            report = preflight_task(task, runtime=self.runtime_result)
            self.after(0, lambda: self._show_preflight(task, report))

        threading.Thread(target=worker, daemon=True).start()

    def _show_preflight(self, task: dict[str, Any], report: dict[str, Any]) -> None:
        self._set_activity("complete" if report.get("ok") else "failed", f"{task['stage']} 检查通过" if report.get("ok") else f"{task['stage']} 检查未通过")
        self.runtime_result = report.get("runtime") or self.runtime_result
        for check in report["checks"]:
            mark = "通过" if check["ok"] else "未通过"
            self._console(f"  {mark}  {check['name']}：{check['detail']}\n")
        self._console("运行前检查通过。\n" if report["ok"] else "运行前检查未通过，计算没有启动。\n")

    def _start_task_async(self, task: dict[str, Any]) -> None:
        if self.running_process is not None and self.running_process.poll() is None:
            messagebox.showwarning("已有任务运行", "一次只能启动一个本地 QE 任务。", parent=self)
            return
        self._set_activity("running", f"准备启动 {task['stage']}")
        self._console(f"\n[{task['stage']}] 启动前重新检查全部条件……\n")

        def preflight_worker() -> None:
            report = preflight_task(task, runtime=self.runtime_result)
            self.after(0, lambda: self._start_after_preflight(task, report))

        threading.Thread(target=preflight_worker, daemon=True).start()

    def _start_after_preflight(self, task: dict[str, Any], report: dict[str, Any]) -> None:
        self._show_preflight(task, report)
        if not report["ok"]:
            if task.get("candidate_queue_path") and self.candidate_batch_active:
                self._stop_candidate_batch("blocked", "运行前检查未通过，批处理没有启动该任务。")
            return
        try:
            process = start_qe_task(task)
        except Exception as exc:
            self._set_activity("failed", f"{task['stage']} 启动失败")
            self._console(f"启动失败：{exc}\n")
            if task.get("candidate_queue_path") and self.candidate_batch_active:
                self._stop_candidate_batch("failed", f"QE 启动失败：{exc}")
            messagebox.showerror("启动失败", str(exc), parent=self)
            return
        self.running_process = process
        self.running_task = task
        self._set_activity("running", f"{task['stage']} 计算运行中")
        self._console(f"[{task['stage']}] 已启动，进程号 {process.pid}。\n")

        def reader() -> None:
            assert process.stdout is not None
            for line in process.stdout:
                self.task_events.put(("line", line))
            self.task_events.put(("done", process.wait()))

        threading.Thread(target=reader, daemon=True).start()
        self.after(150, self._poll_task_events)

    def _poll_task_events(self) -> None:
        try:
            while True:
                kind, value = self.task_events.get_nowait()
                if kind == "line":
                    self._console(value)
                elif kind == "done":
                    self._finish_task(int(value))
        except queue.Empty:
            pass
        if self.running_process is not None and self.running_process.poll() is None:
            self.after(250, self._poll_task_events)

    def _finish_task(self, returncode: int) -> None:
        task = self.running_task
        if task is None:
            return
        if task.get("task_kind") == "kpoint_convergence":
            write_kpoint_task_state(task, "qe_finished" if returncode == 0 else "failed", returncode=returncode)
            self.running_process = None; self.running_task = None
            if returncode == 0:
                self._set_activity("running", "k 点计算完成，正在分析")
                self._console("\n[k 点] 三组 QE 计算已结束，开始自动判定收敛……\n")
                self._analyze_kpoint_async(task)
            else:
                self._set_activity("failed", "k 点测试运行失败")
                self._console(f"\n[k 点] 批量运行失败，返回码 {returncode}。已有输出会保留供诊断。\n")
            return
        if task.get("task_kind") == "cutoff_convergence":
            status = "qe_finished" if returncode == 0 else "failed"
            write_cutoff_task_state(task, status, returncode=returncode)
            self.running_process = None
            self.running_task = None
            if returncode == 0:
                self._set_activity("running", "截断能计算完成，正在分析")
                self._console("\n[截断能] 四组 QE 计算已结束，开始自动判定收敛……\n")
                self._analyze_cutoff_async(task)
            else:
                self._set_activity("failed", "截断能测试运行失败")
                self._console(f"\n[截断能] 批量运行失败，返回码 {returncode}。已有输出会保留供诊断。\n")
            return
        status = "qe_finished" if returncode == 0 else "failed"
        write_task_state(task, status, returncode=returncode)
        if returncode == 0:
            self._set_activity("running", f"{task['stage']} 计算完成，正在分析")
            self._console(f"\n[{task['stage']}] QE 已结束，开始自动提取结构并重算 Fcalc……\n")
            self.running_process = None
            self.running_task = None
            self._analyze_task_async(task)
            return
        else:
            self._set_activity("failed", f"{task['stage']} 运行失败")
            self._console(f"\n[{task['stage']}] 运行失败，返回码 {returncode}。旧输出将保留供诊断。\n")
            if task.get("candidate_queue_path") and self.candidate_batch_active:
                self._stop_candidate_batch("failed", f"{task['candidate_id']} · {task['stage']} 运行失败，返回码 {returncode}。")
        self.running_process = None
        self.running_task = None

    def _analyze_task_async(self, task: dict[str, Any]) -> None:
        self._set_activity("running", f"分析 {task['stage']} 结果")
        self._console(f"\n[{task['stage']}] 正在执行阶段后分析：结构、空间群、周期连接、Fcalc 与衍射警告……\n")

        def worker() -> None:
            try:
                result = analyze_qe_task(
                    task,
                    comparison_root=self.project_root / "output" / "gui_stage_comparisons",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: self._finish_analysis_error(task, e))
                return
            self.after(0, lambda: self._finish_analysis(task, result))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_analysis_error(self, task: dict[str, Any], error: Exception) -> None:
        self._set_activity("failed", f"{task['stage']} 分析失败")
        write_task_state(task, "analysis_failed", error=str(error))
        self._console(f"[{task['stage']}] 自动分析失败：{error}\n")
        if task.get("candidate_queue_path") and self.candidate_batch_active:
            self._stop_candidate_batch("failed", f"{task['candidate_id']} · {task['stage']} 分析失败：{error}")
        messagebox.showerror("阶段分析失败", str(error), parent=self)

    def _finish_analysis(self, task: dict[str, Any], result: dict[str, Any]) -> None:
        self._set_activity("complete", f"{task['stage']} 分析完成")
        self._console(f"[{task['stage']}] 阶段分析完成：{result['status']}\n")
        self._console(f"结果记录：{result['record']}\n")
        if result.get("comparison"):
            self._console("四阶段比较记录已刷新。\n")
        if self.loaded_source_path:
            self.load_case(self.loaded_source_path, target_page="结构优化")
        if task.get("candidate_queue_path") and self.candidate_batch_active:
            self.after(250, self._continue_candidate_batch)

    def _show_task_output(self, task: dict[str, Any]) -> None:
        output = Path(task["expected_output"])
        self._console(f"\n[{task['stage']}] {output}\n", clear=True)
        try:
            lines = output.read_text(encoding="utf-8", errors="replace").splitlines()
            tail = lines[-80:]
            self._console("\n".join(tail) + "\n")
        except OSError as exc:
            self._console(f"无法读取输出：{exc}\n")

    def _page_comparison(self, parent: tk.Widget) -> None:
        vm = self.view_model
        if not vm:
            self._empty(parent)
            return
        self._workflow_page_intro(
            parent, "结果评估", "6. 结果评估",
            "同时看能量、原子受力、晶胞变化和衍射匹配。程序不把衍射强度混入 DFT 能量函数。",
            "实验结构 · S0、原子优化 · S1、晶胞优化 · S2a/S2b",
            "比较能量、受力、晶胞、衍射、对称性与周期拓扑",
            "按用途选择的最终结构、理由与警告",
        )
        self._terminology_help(parent, ("Fcalc", "R1", "ΔR1", "Pareto"))

        queue_root = self.project_root / "output" / "gui_candidate_stage_queues"
        comparison_root = self.project_root / "output" / "gui_candidate_comparisons"
        queues = discover_candidate_stage_queues(vm["case_id"], queue_root)
        candidate_comparisons = discover_candidate_comparisons(vm["case_id"], comparison_root)
        candidate_section = self._section(
            parent, "搜索候选的最终证据整合",
            "DFT能量只在同一阶段按每化学重复单元比较；衍射保持独立指标，并用Pareto集合表达取舍。",
        )
        if queues and not candidate_comparisons:
            action = next_candidate_queue_action(queues[0]["path"])
            if action["kind"] == "complete":
                self._tech_button(
                    candidate_section, "生成候选四阶段比较",
                    lambda p=queues[0]["path"]: self._build_candidate_comparison_async(p),
                    primary=True,
                ).pack(anchor="w")
            else:
                tk.Label(
                    candidate_section,
                    text="候选队列完成 S1、S2a、S2b 后才能生成最终比较；程序不会遗漏未完成候选。",
                    font=("Microsoft YaHei UI", 9), fg=AMBER, bg=PANEL,
                ).pack(anchor="w")
        elif not queues:
            tk.Label(
                candidate_section, text="当前任务没有已建立的候选优化队列。",
                font=("Microsoft YaHei UI", 9), fg=MUTED, bg=PANEL,
            ).pack(anchor="w")
        if candidate_comparisons:
            latest_comparison = candidate_comparisons[0]
            comparison = latest_comparison["comparison"]
            rec = comparison["recommendations"]
            tk.Label(
                candidate_section,
                text=f"比较记录 {comparison['comparison_id']} · {comparison['candidate_count']} 个候选 · 不使用固定权重总分",
                font=("Consolas", 9, "bold"), fg=CYAN, bg=PANEL,
            ).pack(anchor="w", pady=(0, 6))
            candidate_by_id = {item["candidate_id"]: item for item in comparison["candidates"]}
            final_table = ttk.Treeview(
                candidate_section,
                columns=("candidate", "stage", "energy", "r1", "dr1", "warnings"),
                show="headings", height=min(10, comparison["candidate_count"] * 2),
            )
            for column, heading, width in (
                ("candidate", "候选", 175), ("stage", "用途阶段", 75),
                ("energy", "DFT能量 (eV/repeat)", 170), ("r1", "衍射失配", 100),
                ("dr1", "Δ失配 vs S0", 105), ("warnings", "警告数", 70),
            ):
                final_table.heading(column, text=heading); final_table.column(column, width=width, anchor="center")
            for candidate_id, candidate in candidate_by_id.items():
                for stage in ("S1", "S2b"):
                    row = next(item for item in candidate["stages"] if item["stage"] == stage)
                    final_table.insert(
                        "", "end",
                        values=(candidate_id[-16:], stage, f"{row['energy_per_repeat_ev']:.6f}",
                                f"{row['diffraction_mismatch']:.5f}", f"{row['delta_diffraction_from_s0']:+.5f}", len(row["warnings"])),
                        tags=("warning" if row["warnings"] else "normal",),
                    )
            final_table.tag_configure("warning", background=AMBER_SOFT)
            final_table.tag_configure("normal", background=PANEL)
            final_table.pack(fill="x", pady=(0, 8))

            self.candidate_choice_vars = {}
            for purpose, label, key, default_reason in (
                ("experimental_anchored_properties", "实验条件附近性质", "experimental_anchored_candidates", "选择S1以保持实验晶胞，同时使用DFT优化后的原子位置。"),
                ("zero_pressure_properties", "理想零压晶体性质", "zero_pressure_candidates", "选择S2b用于零压下完全放松晶胞长度的性质计算。"),
            ):
                choices = rec[key]
                row = tk.Frame(candidate_section, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
                row.pack(fill="x", pady=3)
                tk.Label(row, text=label, width=20, anchor="w", font=("Microsoft YaHei UI", 9, "bold"), fg=INK, bg=SURFACE).pack(side="left", padx=9, pady=8)
                candidate_var = tk.StringVar(value=choices[0])
                reason_var = tk.StringVar(value=default_reason)
                ttk.Combobox(row, textvariable=candidate_var, values=choices, state="readonly", width=34).pack(side="left", padx=4)
                tk.Entry(row, textvariable=reason_var, bg=PANEL, fg=INK, insertbackground=INK, relief="flat").pack(side="left", fill="x", expand=True, padx=6, ipady=4)
                self.candidate_choice_vars[purpose] = (candidate_var, reason_var)
                self._tech_button(
                    row, "记录选择",
                    lambda p=purpose, cp=latest_comparison["path"]: self._save_candidate_choice(cp, p),
                ).pack(side="right", padx=7)

        chart_body = self._collapsible_section(parent, "变化图（按需展开）", "左图比较各阶段 R1；右图显示晶胞 a、b、c 相对实验晶胞的百分比变化。", expanded=False)
        chart = tk.Canvas(chart_body, height=245, bg=PANEL, highlightthickness=0)
        chart.pack(fill="x")
        chart.bind("<Configure>", lambda event, c=chart, stages=vm["stages"]: self._draw_stage_charts(c, stages, event.width))

        body = self._section(parent, "四阶段定量比较")
        columns = ("stage", "cell", "energy", "force", "r1", "dr1", "symmetry")
        tree = ttk.Treeview(body, columns=columns, show="headings", height=5)
        heads = {"stage": "结构阶段", "cell": "a / b / c (Å)", "energy": "能量 (Ry)", "force": "最大力", "r1": "R1", "dr1": "ΔR1 vs S0", "symmetry": "空间群/拓扑"}
        widths = {"stage": 165, "cell": 175, "energy": 115, "force": 90, "r1": 70, "dr1": 90, "symmetry": 115}
        for col in columns:
            tree.heading(col, text=heads[col])
            tree.column(col, width=widths[col], anchor="center")
        for stage in vm["stages"]:
            cell = "—" if stage["a"] is None else f"{stage['a']:.4f} / {stage['b']:.4f} / {stage['c']:.4f}"
            energy = "—" if stage["energy_Ry"] is None else f"{stage['energy_Ry']:.8f}"
            force = "—" if stage["max_force"] is None else f"{stage['max_force']:.2e}"
            r1 = "—" if stage["r1"] is None else f"{stage['r1']:.5f}"
            dr1 = "—" if stage["delta_r1"] is None else f"{stage['delta_r1']:+.5f}"
            symmetry = f"{stage['space_group'] or '—'} / {stage['topology'] or '—'}"
            tag = "warning" if stage["delta_r1"] is not None and stage["delta_r1"] > 0.01 else "normal"
            tree.insert("", "end", values=(f"{stage['label']} · {stage['stage']}", cell, energy, force, r1, dr1, symmetry), tags=(tag,))
        tree.tag_configure("warning", background=AMBER_SOFT)
        tree.tag_configure("normal", background=PANEL)
        tree.pack(fill="x")

        interpretation = self._section(parent, "如何选择结构", "同一任务保留多个结构，因为它们回答的问题不同。")
        info = vm["interpretation"]
        choices = [
            ("重现实验衍射", info.get("best_experimental_baseline", "S0"), "保留作者报道坐标和实验晶胞"),
            ("实验条件附近的性质", info.get("recommended_experiment_anchored_DFT_structure", "S1"), "实验晶胞不动，原子位置经过 DFT 优化"),
            ("理想零压晶体性质", info.get("recommended_zero_pressure_DFT_structure", "S2b"), "晶胞长度和原子位置在零压下共同优化"),
        ]
        for purpose, stage, explanation in choices:
            row = tk.Frame(interpretation, bg=SURFACE)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=purpose, width=22, anchor="w", font=("Microsoft YaHei UI", 10, "bold"), fg=INK, bg=SURFACE).pack(side="left", padx=12, pady=9)
            tk.Label(row, text=stage, width=8, font=("Microsoft YaHei UI", 10, "bold"), fg=BLUE, bg=SURFACE).pack(side="left")
            tk.Label(row, text=explanation, anchor="w", font=("Microsoft YaHei UI", 9), fg=MUTED, bg=SURFACE).pack(side="left", fill="x", expand=True)

        if not queues:
            decision = self._section(
                parent, "性质计算结构选择",
                "请分别确认实验条件附近与理想零压条件下采用的结构；选择理由会和结构文件一起保存。",
            )
            self.known_structure_choice_vars = {}
            purpose_rows = (
                (
                    "experimental_anchored_properties", "实验条件附近性质", "S1",
                    "选择S1：保持实验晶胞，同时使用DFT优化后的原子位置，用于实验条件附近的性质计算。",
                ),
                (
                    "zero_pressure_properties", "理想零压晶体性质", "S2b",
                    "选择S2b：晶胞长度和原子位置均在零压下优化，用于理想零压晶体性质计算。",
                ),
            )
            for purpose, label, stage, default_reason in purpose_rows:
                task = vm.get("tasks", {}).get(stage)
                row = tk.Frame(decision, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
                row.pack(fill="x", pady=3)
                tk.Label(row, text=label, width=20, anchor="w", font=("Microsoft YaHei UI", 9, "bold"), fg=INK, bg=SURFACE).pack(side="left", padx=9, pady=8)
                tk.Label(row, text=stage, width=6, font=("Microsoft YaHei UI", 10, "bold"), fg=BLUE, bg=SURFACE).pack(side="left")
                reason_var = tk.StringVar(value=default_reason)
                tk.Entry(row, textvariable=reason_var, bg=PANEL, fg=INK, insertbackground=INK, relief="flat").pack(side="left", fill="x", expand=True, padx=6, ipady=4)
                self.known_structure_choice_vars[purpose] = reason_var
                enabled = bool(task and task.get("status") in {"complete", "complete_with_warnings"} and task.get("record") and vm.get("comparison_path"))
                button = self._tech_button(
                    row, "记录选择",
                    lambda p=purpose, s=stage: self._save_known_structure_choice(p, s),
                    primary=True,
                )
                if not enabled:
                    button.configure(state="disabled")
                button.pack(side="right", padx=7)

    def _build_candidate_comparison_async(self, queue_path: str) -> None:
        def worker() -> None:
            try:
                result = build_candidate_stage_comparison(
                    queue_path,
                    self.project_root / "output" / "gui_candidate_comparisons",
                    self.project_root / "schemas" / "masters_candidate_stage_comparison_v1.schema.json",
                )
            except Exception as exc:
                self.after(0, lambda e=exc: messagebox.showerror("候选比较失败", str(e), parent=self))
                return
            self.after(0, lambda: self._finish_workflow_action("候选四阶段比较", result, "结果评估"))

        threading.Thread(target=worker, daemon=True).start()

    def _save_candidate_choice(self, comparison_path: str, purpose: str) -> None:
        candidate_var, reason_var = self.candidate_choice_vars[purpose]
        try:
            result = record_candidate_structure_choice(
                comparison_path, purpose, candidate_var.get(), reason_var.get(),
                self.project_root / "output" / "gui_structure_choices",
                self.project_root / "schemas" / "masters_structure_choice_v1.schema.json",
            )
        except Exception as exc:
            messagebox.showerror("结构选择保存失败", str(exc), parent=self)
            return
        messagebox.showinfo(
            "结构选择已记录",
            f"用途：{purpose}\n候选：{candidate_var.get()}\n记录：{result['path']}",
            parent=self,
        )

    def _save_known_structure_choice(self, purpose: str, stage: str) -> None:
        vm = self.view_model or {}
        task = (vm.get("tasks") or {}).get(stage) or {}
        comparison_path = vm.get("comparison_path")
        reason_var = self.known_structure_choice_vars[purpose]
        try:
            result = record_known_structure_choice(
                comparison_path, purpose, task["record"], reason_var.get(),
                self.project_root / "output" / "gui_structure_choices",
                self.project_root / "schemas" / "masters_structure_choice_v1.schema.json",
            )
        except Exception as exc:
            messagebox.showerror("结构选择保存失败", str(exc), parent=self)
            return
        purpose_label = "实验条件附近性质" if stage == "S1" else "理想零压晶体性质"
        messagebox.showinfo(
            "结构选择已记录",
            f"用途：{purpose_label}\n阶段：{stage}\n选择理由与结构文件已写入可追溯记录。",
            parent=self,
        )

    def _draw_stage_charts(self, canvas: tk.Canvas, stages: list[dict[str, Any]], width: int) -> None:
        canvas.delete("all")
        width = max(width, 760)
        gap = 32
        panel_w = (width - gap) / 2
        colors = ["#607FB8", BLUE, CYAN, GREEN]

        def panel(x0: float, title: str, subtitle: str) -> tuple[float, float, float, float]:
            x1 = x0 + panel_w
            canvas.create_rectangle(x0, 4, x1, 236, fill=SURFACE, outline=BORDER)
            canvas.create_text(x0 + 18, 22, text=title, anchor="w", fill=INK, font=("Microsoft YaHei UI", 10, "bold"))
            canvas.create_text(x0 + 18, 43, text=subtitle, anchor="w", fill=MUTED, font=("Microsoft YaHei UI", 8))
            return x0 + 36, 62, x1 - 18, 205

        # R1 柱图
        left, top, right, bottom = panel(0, "衍射匹配 R1", "数值越低，计算结构与实验强度越接近")
        values = [stage["r1"] for stage in stages if stage["r1"] is not None]
        max_r1 = max(values + [0.14])
        bar_space = (right - left) / max(1, len(stages))
        for index, stage in enumerate(stages):
            value = stage["r1"]
            if value is None:
                continue
            bar_w = min(42, bar_space * 0.52)
            x = left + bar_space * (index + 0.5)
            height = (bottom - top) * value / max_r1
            canvas.create_rectangle(x - bar_w / 2, bottom - height, x + bar_w / 2, bottom, fill=colors[index], outline="")
            canvas.create_text(x, bottom - height - 10, text=f"{value:.3f}", fill=INK, font=("Segoe UI", 8, "bold"))
            canvas.create_text(x, bottom + 15, text=stage["stage"], fill=MUTED, font=("Segoe UI", 8, "bold"))
        canvas.create_line(left, bottom, right, bottom, fill=BORDER)

        # 晶胞百分比变化分组图
        left, top, right, bottom = panel(panel_w + gap, "晶胞变化", "相对 S0 实验晶胞；中心线为 0%")
        zero_y = (top + bottom) / 2
        canvas.create_line(left, zero_y, right, zero_y, fill=BORDER, dash=(3, 3))
        max_abs = 5.0
        axes = [("a", "#4B6ED8"), ("b", "#22A3A8"), ("c", "#E49A35")]
        group_space = (right - left) / max(1, len(stages))
        for index, stage in enumerate(stages):
            center = left + group_space * (index + 0.5)
            base = stages[0]
            for offset, (axis, color) in enumerate(axes):
                value = stage.get(axis)
                reference = base.get(axis)
                if value is None or reference in (None, 0):
                    continue
                delta = 100.0 * (value / reference - 1.0)
                height = (bottom - top) / 2 * min(abs(delta), max_abs) / max_abs
                x0 = center + (offset - 1) * 11 - 4
                y1 = zero_y - height if delta >= 0 else zero_y + height
                canvas.create_rectangle(x0, min(zero_y, y1), x0 + 8, max(zero_y, y1), fill=color, outline="")
            canvas.create_text(center, bottom + 15, text=stage["stage"], fill=MUTED, font=("Segoe UI", 8, "bold"))
        for index, (axis, color) in enumerate(axes):
            lx = left + index * 52
            canvas.create_rectangle(lx, 218, lx + 9, 227, fill=color, outline="")
            canvas.create_text(lx + 14, 222, text=axis, anchor="w", fill=MUTED, font=("Segoe UI", 8))

    def _page_files(self, parent: tk.Widget) -> None:
        vm = self.view_model
        if not vm:
            self._empty(parent)
            return
        self._title(parent, "7. 文件管理", "核对来源文件是否存在，并快速打开 JSON、阶段比较记录或其所在文件夹。")
        self._function_strip(parent, "来源、派生记录与计算产物", "检查路径、哈希与文件存在性", "可追溯、可复核的任务档案")
        body = self._section(parent, "当前任务文件")
        entries = []
        if vm.get("selected_source_path") and vm.get("selected_source_path") != vm["case_path"]:
            entries.append({"role": "上游标准文献 JSON", "path": vm["selected_source_path"], "exists": Path(vm["selected_source_path"]).exists(), "sha256_recorded": True})
        entries.append({"role": "case-input JSON", "path": vm["case_path"], "exists": True, "sha256_recorded": True})
        if vm["comparison_path"]:
            entries.append({"role": "四阶段比较记录", "path": vm["comparison_path"], "exists": Path(vm["comparison_path"]).exists(), "sha256_recorded": False})
        entries.extend(vm["linked_files"])
        for item in entries:
            row = tk.Frame(body, bg=SURFACE)
            row.pack(fill="x", pady=4)
            color = GREEN if item["exists"] else AMBER
            tk.Label(row, text="✓" if item["exists"] else "!", font=("Microsoft YaHei UI", 12, "bold"), fg=color, bg=SURFACE, width=3).pack(side="left", padx=(8, 0), pady=9)
            texts = tk.Frame(row, bg=SURFACE)
            texts.pack(side="left", fill="x", expand=True)
            tk.Label(texts, text=item["role"], font=("Microsoft YaHei UI", 9, "bold"), fg=INK, bg=SURFACE).pack(anchor="w")
            tk.Label(texts, text=item["path"], font=("Microsoft YaHei UI", 8), fg=MUTED, bg=SURFACE, wraplength=660, justify="left").pack(anchor="w")
            tk.Button(row, text="打开位置", command=lambda p=item["path"]: self._open_location(p), relief="flat", bg=BLUE_SOFT, fg=BLUE, padx=10, pady=5, cursor="hand2").pack(side="right", padx=10)

    def _open_location(self, path: str) -> None:
        target = Path(path)
        folder = target if target.is_dir() else target.parent
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(folder))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception as exc:
            messagebox.showerror("无法打开", str(exc), parent=self)


def main() -> None:
    app = MastersApp()
    app.mainloop()


if __name__ == "__main__":
    main()
