#!/usr/bin/env python3
"""Offline tests of the Windows Vcpkg build contract; not a native SDK build."""
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'deployment/ci'))
import build_windows_vcpkg as build


def pe(arch):
    image = bytearray(128)
    image[:2] = b'MZ'
    struct.pack_into('<I', image, 60, 64)
    image[64:68] = b'PE\0\0'
    machine, magic = ((0x14c, 0x10b) if arch == '32' else (0x8664, 0x20b))
    struct.pack_into('<H', image, 68, machine)
    struct.pack_into('<H', image, 88, magic)
    return bytes(image)


class WindowsVcpkgTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_pinned_toolchains(self):
        self.assertRegex(build.VCPKG_COMMIT, r'^[0-9a-f]{40}$')
        for arch, (name, sha, folder, machine) in build.GCC_ASSETS.items():
            self.assertRegex(sha, r'^[0-9a-f]{64}$')
            self.assertIn('msvcrt', name)
            self.assertTrue(name.startswith(machine + '-15.2.0-'))
            self.assertEqual(folder, 'mingw' + arch)

    def test_triplet_matrix(self):
        for qt in ('5', '6'):
            for arch in ('32', '64'):
                with self.subTest(qt=qt, arch=arch):
                    value = build.triplet_text(arch, qt)
                    self.assertIn('set(VCPKG_TARGET_ARCHITECTURE ' + ('x86' if arch == '32' else 'x64') + ')', value)
                    self.assertIn('set(VCPKG_LIBRARY_LINKAGE static)', value)
                    self.assertIn('set(VCPKG_BUILD_TYPE release)', value)
                    self.assertEqual('0x0601' in value, qt == '5')

    def test_module_sets(self):
        for qt, prefix in [('5', 'qt5-'), ('6', 'qt')]:
            mods = {name.split('[')[0] for name in build.packages(qt)}
            self.assertEqual(mods, {prefix + m for m in ['base', 'charts', 'serialport', 'remoteobjects', 'websockets']} | {'openssl'})

    def test_toolchain_path_isolation(self):
        with patch.dict(os.environ, {'PATH': os.pathsep.join(['/msys64/mingw64/bin', '/git/usr/bin', '/git/cmd', '/Windows/System32']), 'QTDIR': 'other', 'VCPKG_ROOT': 'other'}, clear=True):
            env = build.compiler_env(Path('/pinned/bin'))
        self.assertEqual(env['PATH'].split(os.pathsep), [str(Path('/pinned/bin')), '/git/cmd', '/Windows/System32'])
        self.assertNotIn('QTDIR', env)
        self.assertNotIn('VCPKG_ROOT', env)

    def test_import_parser(self):
        log = 'PE header\n\tDLL Name: KERNEL32.dll\n  DLL Name: msvcrt.dll\n  DLL Name: msvcrt.dll\n'
        self.assertEqual(build.dll_imports(log), ['KERNEL32.dll', 'msvcrt.dll'])

    def test_system_imports(self):
        (self.root / 'kernel32.dll').touch()
        (self.root / 'msvcrt.dll').touch()
        build.validate_imports(['kernel32.dll', 'msvcrt.dll'], self.root, True)

    def test_missing_non_system_dll(self):
        with self.assertRaisesRegex(ValueError, 'Non-system'):
            build.validate_imports(['other.dll'], self.root, False)

    def test_sdk_runtime_rejected_even_if_installed(self):
        (self.root / 'libstdc++-6.dll').touch()
        with self.assertRaises(ValueError):
            build.validate_imports(['libstdc++-6.dll'], self.root, False)

    def test_win7_ucrt_rejected(self):
        for name in ['ucrtbase.dll', 'api-ms-win-crt-runtime-l1-1-0.dll']:
            (self.root / name).touch()
            with self.assertRaisesRegex(ValueError, 'UCRT'):
                build.validate_imports([name], self.root, True)

    def test_empty_import_table_rejected(self):
        with self.assertRaises(ValueError):
            build.validate_imports([], self.root, False)

    def test_post_win7_import_rejected(self):
        exe = self.root / 'app.exe'
        exe.write_bytes(pe('32'))
        system = self.root / 'SysWOW64'
        system.mkdir()
        (system / 'kernel32.dll').touch()
        log = 'DLL Name: kernel32.dll\n    1234  123 GetSystemTimePreciseAsFileTime\n'
        with patch.dict(os.environ, {'SystemRoot': str(self.root)}), patch.object(build, 'run', return_value=log):
            with self.assertRaisesRegex(ValueError, 'Post-Windows-7'):
                build.audit_exe(exe, '32', '5', self.root, {})
            build.audit_exe(exe, '32', '6', self.root, {})

    def test_all_four_packages(self):
        for qt in ('5', '6'):
            for arch in ('32', '64'):
                with self.subTest(qt=qt, arch=arch):
                    exe = self.root / 'app.exe'
                    exe.write_bytes(pe(arch))
                    helper = None
                    if arch == '64':
                        helper = self.root / 'host.exe'
                        helper.write_bytes(pe('32'))
                    path = build.package(exe, helper, self.root, qt, arch)
                    self.assertTrue(path.name.endswith(f'-win{arch}-qt{qt}.zip'))
                    with zipfile.ZipFile(path) as archive:
                        self.assertEqual(set(archive.namelist()), build.release_assets.windows_members(arch))
                        self.assertEqual(archive.read('FastECU.exe'), pe(arch))

    def test_wrong_helper_rejected(self):
        exe = self.root / 'app.exe'
        exe.write_bytes(pe('64'))
        helper = self.root / 'host.exe'
        helper.write_bytes(pe('64'))
        with self.assertRaises(ValueError):
            build.package(exe, helper, self.root, '5', '64')

    def test_missing_helper_rejected(self):
        exe = self.root / 'app.exe'
        exe.write_bytes(pe('64'))
        with self.assertRaises(ValueError):
            build.package(exe, None, self.root, '6', '64')

    def test_windows_only_opt_in(self):
        pro = (ROOT / 'FastECU.pro').read_text()
        self.assertIn('win32:contains(CONFIG, fastecu_vcpkg)', pro)
        self.assertIn('!exists($$FASTECU_VCPKG_PREFIX/lib/libcrypto.a)', pro)
        self.assertIn('equals(QT_MAJOR_VERSION, 5):DEFINES += WINVER=0x0601 _WIN32_WINNT=0x0601', pro)
        for arch in ('i386', 'x86_64'):
            self.assertIn(f'win32:!contains(CONFIG, fastecu_vcpkg):contains(QT_ARCH, {arch})', pro)


if __name__ == '__main__':
    unittest.main(verbosity=2)
