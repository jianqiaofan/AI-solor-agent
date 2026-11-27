"""本机 AutoCAD 路径只写在 machine.local.json。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cad.install import load_executable, program_from_user, save_executable
from cad.program import _parse_lnk_target, prog_ids_for


def _lnk(target: str) -> bytes:
    header = bytearray(76)
    header[0:4] = (76).to_bytes(4, "little")
    header[0x14:0x18] = (0x2).to_bytes(4, "little")
    encoded = target.encode("utf-16le") + b"\x00\x00"
    ascii_path = target.encode("ascii") + b"\x00"
    header_size = 0x24
    local_off = header_size
    unicode_off = local_off + len(ascii_path)
    info = bytearray(unicode_off + len(encoded))
    info[4:8] = header_size.to_bytes(4, "little")
    info[8:12] = (1).to_bytes(4, "little")
    info[16:20] = local_off.to_bytes(4, "little")
    info[28:32] = unicode_off.to_bytes(4, "little")
    info[local_off:local_off + len(ascii_path)] = ascii_path
    info[unicode_off:] = encoded
    info[0:4] = len(info).to_bytes(4, "little")
    return bytes(header) + bytes(info)


class InstallTests(unittest.TestCase):
    def test_path_is_written_only_to_the_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root / "machine.local.json"
            exe = root / "AutoCAD 2024" / "acad.exe"
            exe.parent.mkdir()
            exe.write_bytes(b"")
            with patch("cad.install.CONFIG", config):
                save_executable(exe)
                self.assertEqual(load_executable(), exe)
            saved = json.loads(config.read_text(encoding="utf-8"))
            self.assertEqual(saved["autocad"]["executable"], str(exe))
            self.assertEqual(saved["autocad"]["version"], "2024")

    def test_user_text_can_name_the_executable(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "acad.exe"
            exe.write_bytes(b"")
            found, problem = program_from_user(f"安装在 {exe}")
        self.assertEqual(found, exe)
        self.assertEqual(problem, "")

    def test_a_missing_path_is_reported(self) -> None:
        found, problem = program_from_user(r"用 D:\missing\acad.exe")
        self.assertIsNone(found)
        self.assertIn("没有找到", problem)

    def test_shortcut_bytes_point_at_acad(self) -> None:
        target = r"D:\Program Files\Autodesk\AutoCAD 2024\acad.exe"
        self.assertEqual(_parse_lnk_target(_lnk(target)), Path(target))

    def test_prog_id_follows_the_year_in_the_path(self) -> None:
        self.assertEqual(
            prog_ids_for(Path(r"D:\Autodesk\AutoCAD 2020\acad.exe"))[0],
            "AutoCAD.Application.23.1",
        )
        self.assertEqual(
            prog_ids_for(Path(r"D:\Autodesk\AutoCAD 2024\acad.exe"))[0],
            "AutoCAD.Application.24.3",
        )
