"""通过本机 SAP2000 OAPI 建模、运行并读回杆件内力。

build 建一次模型：材料、截面表里的全部截面、杆件、柱脚、荷载和组合。
建模完成后对每个视口按 F3（视图 → 恢复全视图），让整榀支架落在窗口里。
solve 按给定的截面分配运行一次分析，可以反复调用。
全部结果读回之后，询问是否关闭 SAP2000。
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

_MB_YESNO = 0x00000004
_MB_ICONINFORMATION = 0x00000040
_MB_DEFBUTTON2 = 0x00000100
_MB_SETFOREGROUND = 0x00010000
_MB_TOPMOST = 0x00040000
_IDYES = 6

_KN_M_C = 6
_GRAVITY = 10
_FORCE_PER_LENGTH = 1
_STEEL = 1
_WEIGHT_PER_VOLUME = 1
_G = 9.80665


class SapSession:
    def __init__(self, program: Path) -> None:
        self.program = program
        self.model: Any = None
        self._application: Any = None
        self._members: list[dict[str, Any]] = []
        self._cases: list[dict[str, Any]] = []
        self._combinations: list[dict[str, Any]] = []
        self._model_path: Path | None = None
        self._analyzed = False

    def build(
        self,
        members: list[dict[str, Any]],
        cases: list[dict[str, Any]],
        combinations: list[dict[str, Any]],
        table: dict[str, Any] | dict[str, dict[str, Any]],
        model_path: Path,
        material: dict[str, Any] | dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._members = members
        self._cases = cases
        self._combinations = combinations
        self._model_path = model_path
        self._start()
        self._define(table, material)
        points = self._draw(members)
        self._support(members, points)
        self._loads(members, cases, combinations)
        self._show_model()

    def solve(self, assignment: dict[str, str]) -> dict[str, list[dict[str, Any]]]:
        model = self.model
        if self._analyzed:
            _check(model.SetModelIsLocked(False), "解锁模型")
        for member in self._members:
            _check(
                model.FrameObj.SetSection(member["sap_name"], assignment[member["id"]], 0),
                f"给 {member['id']} 指定截面",
            )
        assert self._model_path is not None
        self._model_path.parent.mkdir(parents=True, exist_ok=True)
        # 分析前必须先存盘。分析后再保存会解锁模型并清掉结果，所以内力要在下一次保存之前读完。
        _check(model.File.Save(str(self._model_path)), "保存模型")
        self._analyze(self._cases)
        self._require_finished(self._cases)
        self._analyzed = True
        return self._read_forces(self._members, self._cases, self._combinations)

    def offer_close(self) -> None:
        """结果已经读回之后询问。选是才退出；关闭失败也不丢掉已经取出的结果。"""
        if self._application is None:
            return
        try:
            close = _ask_close_sap()
        except OSError:
            return
        if not close:
            return
        try:
            # 分析前已经存过盘。这里再保存会清掉 SAP2000 里的结果，所以退出时不再保存。
            _check(self._application.ApplicationExit(False), "关闭 SAP2000")
        except RuntimeError:
            return
        self.model = None
        self._application = None

    def _start(self) -> None:
        import comtypes.client

        library = self.program.parent / "NativeAPI" / "x64" / "SAP2000v1.tlb"
        if library.is_file():
            comtypes.client.GetModule(str(library))
        import comtypes.gen.SAP2000v1 as sap

        helper = comtypes.client.CreateObject("SAP2000v1.Helper")
        helper = helper.QueryInterface(sap.cHelper)
        sap_object = helper.CreateObject(str(self.program))
        _check(sap_object.ApplicationStart(_KN_M_C, True), "启动 SAP2000")
        self._application = sap_object
        self.model = sap_object.SapModel

    def _define(
        self,
        table: dict[str, Any] | dict[str, dict[str, Any]],
        material: dict[str, Any] | dict[str, dict[str, Any]] | None = None,
    ) -> None:
        """定义材料和截面。

        table 可以是一张截面表，也可以是按角色分好的多张表
        （{"beam": 主梁表, "column": 立柱表}）。material 同理，可以是
        一种材质，也可以是按角色分好的多种材质。
        """
        model = self.model
        tables = table if isinstance(table, dict) and "sections" not in table else {"beam": table}
        if material is None:
            materials = {}
            for role, one in tables.items():
                from sap2000.sections import select_material

                materials[role] = select_material(one)
        elif isinstance(material, dict) and "name" not in material:
            materials = material
        else:
            materials = {role: material for role in tables}

        _check(model.InitializeNewModel(_KN_M_C), "初始化模型")
        _check(model.File.NewBlank(), "新建空模型")
        _check(model.SetPresentUnits(_KN_M_C), "设置单位")

        for role in sorted(tables):
            one = tables[role]
            mat = materials.get(role)
            if mat is None:
                continue
            self._define_material(mat)
            for section in one["sections"]:
                self._define_section(section, str(mat["name"]), one)

        # 只保留所在平面内的平动和弯曲，避免一根直线模型在平面外成为机构。
        _check(model.Analyze.SetActiveDOF([False, True, True, True, False, False]), "设置平面自由度")

    def _define_material(self, material: dict[str, Any]) -> None:
        model = self.model
        name = str(material["name"])
        _check(model.PropMaterial.SetMaterial(name, _STEEL), f"定义材料 {name}")
        _check(
            model.PropMaterial.SetMPIsotropic(
                name,
                float(material["E_mpa"]) * 1e3,
                float(material["poisson"]),
                float(material["thermal_expansion"]),
            ),
            f"定义 {name} 的弹性模量",
        )
        weight = float(material["density_kg_m3"]) * _G / 1000.0
        _check(model.PropMaterial.SetWeightAndMass(name, _WEIGHT_PER_VOLUME, weight), f"定义 {name} 的重度")

    def _define_section(
        self,
        section: dict[str, Any],
        material_name: str,
        table: dict[str, Any] | None = None,
    ) -> None:
        """定义一个截面。

        正八角管用 across_flats_mm 作截面高度。W 形钢用 depth_mm 作 t3、
        flange_width_mm 作 t2，强轴绕腹板（t3 方向）弯曲。

        across_flats_mm 是表里的属性，不是每一行截面的属性，所以整张表传进来。
        """
        model = self.model
        area = float(section["area_mm2"]) * 1e-6
        shear = float(section["shear_area_mm2"]) * 1e-6
        inertia = float(section["I_mm4"]) * 1e-12
        elastic = float(section["W_el_mm3"] if "W_el_mm3" in section else section["W_el_corner_mm3"]) * 1e-9
        plastic = float(section["W_pl_mm3"] if "W_pl_mm3" in section else section["W_pl_corner_mm3"]) * 1e-9
        radius = float(section["radius_of_gyration_mm"]) / 1000.0
        if "depth_mm" in section:
            depth = float(section["depth_mm"]) / 1000.0
            width = float(section["flange_width_mm"]) / 1000.0
        else:
            # 正八角管：对边距离在表上，不在行上。
            across = (table or {}).get("across_flats_mm")
            if across is None:
                raise ValueError(f"截面 {section['name']} 缺少 across_flats_mm。")
            depth = width = float(across) / 1000.0
        _check(
            model.PropFrame.SetGeneral(
                section["name"],
                material_name,
                depth,
                width,
                area,
                shear,
                shear,
                float(section["torsion_constant_mm4"]) * 1e-12,
                inertia,
                inertia,
                elastic,
                elastic,
                plastic,
                plastic,
                radius,
                radius,
            ),
            f"定义截面 {section['name']}",
        )

    def _draw(self, members: list[dict[str, Any]]) -> dict[tuple[float, float, float], str]:
        points: dict[tuple[float, float, float], str] = {}
        for member in members:
            for end in (member["i"], member["j"]):
                key = _key(end)
                if key in points:
                    continue
                name = f"P{len(points) + 1}"
                created, code = self.model.PointObj.AddCartesian(key[0], key[1], key[2], name, name)
                _check(code, f"建立节点 {name}")
                points[key] = str(created)
        for member in members:
            i_name = points[_key(member["i"])]
            j_name = points[_key(member["j"])]
            created, code = self.model.FrameObj.AddByPoint(
                i_name,
                j_name,
                member["id"],
                member["section"],
                member["id"],
            )
            _check(code, f"建立杆件 {member['id']}")
            member["sap_name"] = str(created)
            _check(
                self.model.FrameObj.SetOutputStations(str(created), 1, 0.2, 5, False, False),
                f"设置 {member['id']} 的输出点",
            )
        return points

    def _support(
        self,
        members: list[dict[str, Any]],
        points: dict[tuple[float, float, float], str],
    ) -> None:
        for member in members:
            base = member.get("base")
            if base is None:
                continue
            # UY、UZ 固定，平面内转角放开。
            _check(
                self.model.PointObj.SetRestraint(
                    points[_key(base)],
                    [False, True, True, False, False, False],
                ),
                f"设置 {member['id']} 柱脚铰接",
            )

    def _loads(
        self,
        members: list[dict[str, Any]],
        cases: list[dict[str, Any]],
        combinations: list[dict[str, Any]],
    ) -> None:
        model = self.model
        beams = [item for item in members if item["role"] == "beam"]
        for case in cases:
            _check(
                model.LoadPatterns.Add(case["id"], case["pattern"], float(case.get("self_weight", 0)), True),
                f"建立荷载工况 {case['id']}",
            )
            for beam in beams:
                _check(
                    model.FrameObj.SetLoadDistributed(
                        beam["sap_name"],
                        case["id"],
                        _FORCE_PER_LENGTH,
                        _GRAVITY,
                        0,
                        1,
                        case["value"],
                        case["value"],
                        "Global",
                        True,
                        True,
                    ),
                    f"把 {case['id']} 加到 {beam['id']}",
                )
        for combo in combinations:
            _check(model.RespCombo.Add(combo["id"], 0), f"建立组合 {combo['id']}")
            for factor in combo["factors"]:
                _check(
                    model.RespCombo.SetCaseList(combo["id"], 0, factor["case_id"], factor["factor"]),
                    f"写入组合 {combo['id']}",
                )

    def _show_model(self) -> None:
        """刷新图形后按 F3。RefreshView 的缩放不会按模型范围重算。"""
        _check(self.model.View.RefreshView(0, False), "刷新视图")
        _restore_full_views()

    def _analyze(self, cases: list[dict[str, Any]]) -> None:
        model = self.model
        _check(model.Analyze.SetRunCaseFlag("", False, True), "关闭默认分析工况")
        for case in cases:
            _check(model.Analyze.SetRunCaseFlag(case["id"], True, False), f"准备运行 {case['id']}")
        # 计算过程中先看整榀。分析结束会切到变形图，并沿用原来的缩放，所以算完再恢复一次。
        self._show_model()
        _check(model.Analyze.RunAnalysis(), "运行分析")
        self._show_model()

    def _require_finished(self, cases: list[dict[str, Any]]) -> None:
        status = self.model.Analyze.GetCaseStatus(0, [], [])
        names = list(status[1])
        values = [int(item) for item in status[2]]
        wanted = {case["id"] for case in cases}
        failed = [name for name, value in zip(names, values) if name in wanted and value != 4]
        if failed:
            raise RuntimeError("这些工况没有算完：" + "、".join(failed))

    def _read_forces(
        self,
        members: list[dict[str, Any]],
        cases: list[dict[str, Any]],
        combinations: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        setup = self.model.Results.Setup
        _check(setup.DeselectAllCasesAndCombosForOutput(), "清空结果选择")
        for case in cases:
            _check(setup.SetCaseSelectedForOutput(case["id"], True), f"选择工况 {case['id']}")
        for combo in combinations:
            _check(setup.SetComboSelectedForOutput(combo["id"], True), f"选择组合 {combo['id']}")
        found: dict[str, list[dict[str, Any]]] = {}
        for member in members:
            found[member["id"]] = _frame_rows(self.model, member["sap_name"])
        return found


def _frame_rows(model: Any, name: str) -> list[dict[str, Any]]:
    result = model.Results.FrameForce(name, 0, 0, [], [], [], [], [], [], [], [], [], [], [], [], [])
    if not isinstance(result, (tuple, list)) or len(result) < 15:
        raise RuntimeError(f"读不到 {name} 的内力。")
    count = int(result[0])
    case = result[5]
    p, v2, v3, t, m2, m3, code = result[8], result[9], result[10], result[11], result[12], result[13], result[14]
    _check(code, f"读取 {name} 的内力")
    if count <= 0:
        raise RuntimeError(f"{name} 没有内力结果。")
    rows = []
    for index in range(count):
        rows.append(
            {
                "case": str(case[index]),
                "P": float(p[index]),
                "V2": float(v2[index]),
                "V3": float(v3[index]),
                "T": float(t[index]),
                "M2": float(m2[index]),
                "M3": float(m3[index]),
            }
        )
    return rows


_VIEW_PANE_MIN = 200
_VK_F3 = 0x72
_KEYEVENTF_KEYUP = 0x0002
_INPUT_KEYBOARD = 1
_WM_LBUTTONDOWN = 0x0201
_WM_LBUTTONUP = 0x0202
_MK_LBUTTON = 0x0001
_GA_ROOT = 2
_SW_RESTORE = 9

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class _RECT(ctypes.Structure):
    _fields_ = (
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    )


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = (
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", wintypes.WPARAM),
    )


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", wintypes.WPARAM),
    )


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = (
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    )


class _INPUT_UNION(ctypes.Union):
    _fields_ = (("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT))


class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = (("type", wintypes.DWORD), ("u", _INPUT_UNION))


_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = (_WNDENUMPROC, wintypes.LPARAM)
_user32.EnumWindows.restype = wintypes.BOOL
_user32.EnumChildWindows.argtypes = (wintypes.HWND, _WNDENUMPROC, wintypes.LPARAM)
_user32.EnumChildWindows.restype = wintypes.BOOL
_user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_user32.GetWindowTextW.restype = ctypes.c_int
_user32.IsWindowVisible.argtypes = (wintypes.HWND,)
_user32.IsWindowVisible.restype = wintypes.BOOL
_user32.IsIconic.argtypes = (wintypes.HWND,)
_user32.IsIconic.restype = wintypes.BOOL
_user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(_RECT))
_user32.GetWindowRect.restype = wintypes.BOOL
_user32.GetParent.argtypes = (wintypes.HWND,)
_user32.GetParent.restype = wintypes.HWND
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
_user32.GetAncestor.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.AttachThreadInput.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
_user32.AttachThreadInput.restype = wintypes.BOOL
_user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
_user32.ShowWindow.restype = wintypes.BOOL
_user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
_user32.SetForegroundWindow.restype = wintypes.BOOL
_user32.BringWindowToTop.argtypes = (wintypes.HWND,)
_user32.BringWindowToTop.restype = wintypes.BOOL
_user32.SetFocus.argtypes = (wintypes.HWND,)
_user32.SetFocus.restype = wintypes.HWND
_user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_user32.PostMessageW.restype = wintypes.BOOL
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def _full_view_panes(
    nodes: list[tuple[int, int, int, int, int, tuple[int, ...]]],
) -> list[int]:
    """挑出要按 F3 的视口。

    每项是 (hwnd, width, height, x, y, child_hwnds)。
    外层框架里如果还有大视口，就只按里面的，工具条这种扁窗口不算。
    """
    large = {
        hwnd
        for hwnd, width, height, _x, _y, _kids in nodes
        if width >= _VIEW_PANE_MIN and height >= _VIEW_PANE_MIN
    }
    panes = [
        (y, x, hwnd)
        for hwnd, _width, _height, x, y, kids in nodes
        if hwnd in large and not any(kid in large for kid in kids)
    ]
    panes.sort()
    return [hwnd for _y, _x, hwnd in panes]


def _restore_full_views() -> None:
    """对每个可见视口执行视图 → 恢复全视图（F3）。找不到窗口就不按键。"""
    root = _sap_root()
    if root is None:
        return
    panes = _full_view_panes(_window_nodes(root)) or [root]
    for pane in panes:
        _focus_and_restore(root, pane)


def _sap_root() -> int | None:
    found: list[int] = []

    @_WNDENUMPROC
    def visit(hwnd: int, _lparam: int) -> bool:
        if not _user32.IsWindowVisible(hwnd):
            return True
        length = int(_user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buffer, length + 1)
        if buffer.value.startswith("SAP2000"):
            found.append(int(hwnd))
        return True

    _user32.EnumWindows(visit, 0)
    return found[0] if found else None


def _window_nodes(root: int) -> list[tuple[int, int, int, int, int, tuple[int, ...]]]:
    hwnds = [root]

    @_WNDENUMPROC
    def visit(hwnd: int, _lparam: int) -> bool:
        hwnds.append(int(hwnd))
        return True

    _user32.EnumChildWindows(root, visit, 0)
    children: dict[int, list[int]] = {hwnd: [] for hwnd in hwnds}
    for hwnd in hwnds:
        if hwnd == root:
            continue
        parent = int(_user32.GetParent(hwnd) or 0)
        children.setdefault(parent, []).append(hwnd)
    nodes: list[tuple[int, int, int, int, int, tuple[int, ...]]] = []
    for hwnd in hwnds:
        if not _user32.IsWindowVisible(hwnd):
            continue
        rect = _RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            continue
        width = int(rect.right - rect.left)
        height = int(rect.bottom - rect.top)
        nodes.append((hwnd, width, height, int(rect.left), int(rect.top), tuple(children.get(hwnd, []))))
    return nodes


def _focus_and_restore(root: int, pane: int) -> None:
    current = int(_kernel32.GetCurrentThreadId())
    target = int(_user32.GetWindowThreadProcessId(root, None))
    foreground = _user32.GetForegroundWindow()
    foreground_thread = int(_user32.GetWindowThreadProcessId(foreground, None)) if foreground else 0
    _user32.AttachThreadInput(current, target, True)
    if foreground_thread and foreground_thread not in (current, target):
        _user32.AttachThreadInput(current, foreground_thread, True)
    try:
        if _user32.IsIconic(root):
            _user32.ShowWindow(root, _SW_RESTORE)
        _user32.SetForegroundWindow(root)
        _user32.BringWindowToTop(root)
        _user32.SetFocus(pane)
        _user32.PostMessageW(pane, _WM_LBUTTONDOWN, _MK_LBUTTON, _mouse_lparam(4, 4))
        _user32.PostMessageW(pane, _WM_LBUTTONUP, 0, _mouse_lparam(4, 4))
        time.sleep(0.12)
        active = _user32.GetForegroundWindow()
        if int(_user32.GetAncestor(active, _GA_ROOT) or 0) != root and int(active or 0) != root:
            return
        _tap_f3()
        time.sleep(0.2)
    finally:
        _user32.AttachThreadInput(current, target, False)
        if foreground_thread and foreground_thread not in (current, target):
            _user32.AttachThreadInput(current, foreground_thread, False)


def _mouse_lparam(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def _tap_f3() -> None:
    down = _INPUT(type=_INPUT_KEYBOARD, ki=_KEYBDINPUT(wVk=_VK_F3))
    up = _INPUT(type=_INPUT_KEYBOARD, ki=_KEYBDINPUT(wVk=_VK_F3, dwFlags=_KEYEVENTF_KEYUP))
    events = (_INPUT * 2)(down, up)
    _user32.SendInput(2, events, ctypes.sizeof(_INPUT))


def _ask_close_sap() -> bool:
    """置顶询问。计算在后台线程里跑，用系统对话框才能盖在 SAP2000 窗口上面。"""
    answer = ctypes.windll.user32.MessageBoxW(
        None,
        "计算已完成，结果已提取。\n是否关闭 SAP2000？",
        "ESET Solor 设计助手",
        _MB_YESNO | _MB_ICONINFORMATION | _MB_DEFBUTTON2 | _MB_SETFOREGROUND | _MB_TOPMOST,
    )
    return int(answer) == _IDYES


def _key(point: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(round(float(value), 6) for value in point)


def _check(result: Any, action: str) -> None:
    code = result[-1] if isinstance(result, tuple) else result
    if isinstance(code, int) and code != 0:
        raise RuntimeError(f"{action}失败，SAP2000 返回 {code}。")
