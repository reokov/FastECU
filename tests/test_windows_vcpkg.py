#!/usr/bin/env python3
"""Offline tests of the Windows Vcpkg build contract; not a native SDK build."""
import os
from pathlib import Path
import struct
import subprocess
import shutil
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

    def test_release_refuses_source_builds(self):
        for qt in ('5', '6'):
            for arch in ('32', '64'):
                prepare = build.install_command(self.root, self.root, arch, qt, False)
                release = build.install_command(self.root, self.root, arch, qt, True)
                self.assertEqual(release, prepare + ['--only-binarycaching'])
                self.assertIn('--classic', release)

    def test_sdk_manifest_round_trip_and_wrong_target(self):
        for qt in ('5', '6'):
            for arch in ('32', '64'):
                cache = self.root / (qt + arch)
                cache.mkdir()
                (cache / 'abc.zip').write_bytes(b'package')
                build.write_cache_manifest(cache, arch, qt)
                build.verify_cache_manifest(cache, arch, qt)
                with self.assertRaises(ValueError):
                    build.verify_cache_manifest(cache, '64' if arch == '32' else '32', qt)
                with self.assertRaises(ValueError):
                    build.verify_cache_manifest(cache, arch, '6' if qt == '5' else '5')

    def test_sdk_manifest_rejects_changed_dependency_configuration(self):
        (self.root / 'abc.zip').write_bytes(b'package')
        build.write_cache_manifest(self.root, '32', '6')
        with patch.object(build, 'packages', return_value=['different-port']):
            with self.assertRaises(ValueError):
                build.verify_cache_manifest(self.root, '32', '6')
        with patch.object(build, 'triplet_text', return_value='different ABI'):
            with self.assertRaises(ValueError):
                build.verify_cache_manifest(self.root, '32', '6')
        # Application build logic is not part of the SDK identity.
        self.assertNotIn('builder_sha256', build.cache_manifest(self.root, '32', '6'))

    def test_sdk_manifest_corruption(self):
        pkg = self.root / 'abc.zip'
        pkg.write_bytes(b'original')
        build.write_cache_manifest(self.root, '32', '5')
        pkg.write_bytes(b'corrupted')
        with self.assertRaises(ValueError):
            build.verify_cache_manifest(self.root, '32', '5')

    def test_sdk_manifest_missing_or_extra_package(self):
        pkg = self.root / 'abc.zip'
        pkg.write_bytes(b'package')
        build.write_cache_manifest(self.root, '32', '5')
        extra = self.root / 'other.zip'
        extra.write_bytes(b'other')
        with self.assertRaises(ValueError):
            build.verify_cache_manifest(self.root, '32', '5')
        extra.unlink()
        pkg.unlink()
        with self.assertRaises(ValueError):
            build.verify_cache_manifest(self.root, '32', '5')

    def test_empty_sdk_rejected(self):
        with self.assertRaises(ValueError):
            build.write_cache_manifest(self.root, '64', '6')

    def test_missing_manifest_rejected(self):
        (self.root / 'abc.zip').write_bytes(b'package')
        with self.assertRaises(FileNotFoundError):
            build.verify_cache_manifest(self.root, '64', '6')

    def qmake_fixture(self, qt):
        prefix = self.root / 'installed' / 'x86-mingw-static'
        tools = prefix / 'tools' / ('qt5' if qt == '5' else 'Qt6')
        qmake = tools / 'bin' / 'qmake.exe'
        qmake.parent.mkdir(parents=True)
        qmake.touch()
        headers = prefix / 'include' / ('qt5' if qt == '5' else 'Qt6')
        headers.mkdir(parents=True)
        (prefix / 'lib').mkdir()
        (tools / 'qt_release.conf').write_text(
            '[Paths]\nPrefix=${CURRENT_INSTALLED_DIR}\n'
            'Libraries=lib\nHeaders=' + headers.relative_to(prefix).as_posix() + '\n'
            'HostPrefix=${CURRENT_HOST_INSTALLED_DIR}\n')
        (qmake.parent / 'qt.conf').write_text('[Paths]\nPrefix=..\n')
        return prefix, qmake, headers

    def test_qmake_uses_explicit_release_configuration(self):
        for qt in ('5', '6'):
            with self.subTest(qt=qt):
                prefix, qmake, headers = self.qmake_fixture(qt)
                conf = qmake.parent / 'qt.conf'
                values = {'QT_VERSION': build.QT_VERSIONS[qt],
                          'QT_INSTALL_PREFIX': str(prefix),
                          'QT_INSTALL_LIBS': str(prefix / 'lib'),
                          'QT_INSTALL_HEADERS': str(headers)}
                def query(args, **kwargs):
                    # The old bare -query selected tools/Qt6 instead of the SDK.
                    self.assertEqual(args[:4], [qmake, '-query', '-qtconf', conf])
                    self.assertIn('Prefix=' + prefix.as_posix(), conf.read_text())
                    self.assertNotIn('${', conf.read_text())
                    return values[args[-1]]
                with patch.object(build, 'run', side_effect=query) as invoke:
                    self.assertEqual(build.configure_qmake(prefix, qt, {'PATH': ''}), qmake)
                    self.assertEqual(invoke.call_count, 4)
                # Remove this fixture before testing the other major version.
                import shutil
                shutil.rmtree(prefix)

    def test_qmake_rejects_wrong_resolved_library_path(self):
        prefix, _, headers = self.qmake_fixture('6')
        values = {'QT_VERSION': '6.12.0', 'QT_INSTALL_PREFIX': str(prefix),
                  'QT_INSTALL_LIBS': str(self.root / 'wrong'), 'QT_INSTALL_HEADERS': str(headers)}
        with patch.object(build, 'run', side_effect=lambda args, **kw: values[args[-1]]):
            with self.assertRaisesRegex(ValueError, 'QT_INSTALL_LIBS'):
                build.configure_qmake(prefix, '6', {'PATH': ''})

    def test_qmake_rejects_unexpanded_template(self):
        prefix, qmake, _ = self.qmake_fixture('6')
        (qmake.parent.parent / 'qt_release.conf').write_text('[Paths]\nPrefix=${UNKNOWN}\n')
        with patch.object(build, 'run') as invoke:
            with self.assertRaisesRegex(ValueError, 'Unresolved variable'):
                build.configure_qmake(prefix, '6', {'PATH': ''})
            invoke.assert_not_called()

    def test_build_uses_same_qt_conf_as_queries(self):
        _, qmake, _ = self.qmake_fixture('6')
        out = self.root / 'test-build'
        def invoke(args, **kwargs):
            if args[0] == qmake:
                self.assertEqual(args[:3], [qmake, '-qtconf', qmake.parent / 'qt.conf'])
            else:
                (out / 'fixture.exe').write_bytes(pe('32'))
        with patch.object(build, 'run', side_effect=invoke):
            self.assertEqual(build.build_qmake(qmake, self.root, {}, self.root / 'fixture.pro',
                                              out, 'fixture'), out / 'fixture.exe')

    def test_qt5_recipe_patch_and_source_guard(self):
        path = self.root / build.QT5_RECIPE
        path.parent.mkdir(parents=True)
        path.write_text('before\n' + build.QT5_ORIGINAL + 'after\n')
        build.patch_qt5_recipe(self.root)
        self.assertEqual(path.read_text(), 'before\n' + build.QT5_FIXED + 'after\n')
        with self.assertRaises(ValueError):
            build.patch_qt5_recipe(self.root)
        path.write_text('before\n' + build.QT5_ORIGINAL * 2)
        with self.assertRaises(ValueError):
            build.patch_qt5_recipe(self.root)

    @unittest.skipUnless(shutil.which('cmake'), 'CMake is required to exercise the patched recipe')
    def test_qt5_recipe_runs_only_requested_makefile_fix(self):
        # Execute the real replacement in CMake, checking each build mode.
        script = self.root / 'recipe.cmake'
        script.write_text('function(qt_fix_makefile_install path)\n'
                          '  file(APPEND "${OUTPUT}" "${path}\\n")\n'
                          'endfunction()\n'
                          'set(CURRENT_BUILDTREES_DIR buildtrees)\n'
                          'set(TARGET_TRIPLET target)\n' + build.QT5_FIXED)
        out = self.root / 'calls.txt'
        for mode, expected in ((None, ['dbg', 'rel']), ('release', ['rel']), ('debug', ['dbg'])):
            with self.subTest(mode=mode):
                out.write_text('')
                command = ['cmake', '-DOUTPUT=' + str(out)]
                if mode:
                    command.append('-DVCPKG_BUILD_TYPE=' + mode)
                subprocess.run(command + ['-P', str(script)], check=True, capture_output=True)
                self.assertEqual(out.read_text().splitlines(), ['buildtrees/target-' + m + '/' for m in expected])

    def test_qt5_recipe_patch_part_of_cache_identity(self):
        (self.root / 'abc.zip').write_bytes(b'package')
        self.assertEqual(build.recipe_patches('6'), {})
        self.assertIn(build.QT5_RECIPE, build.recipe_patches('5'))
        build.write_cache_manifest(self.root, '32', '5')
        with patch.object(build, 'QT5_FIXED', build.QT5_FIXED + '# new patch'):
            with self.assertRaises(ValueError):
                build.verify_cache_manifest(self.root, '32', '5')
        build.write_cache_manifest(self.root, '32', '6')
        with patch.object(build, 'QT5_FIXED', build.QT5_FIXED + '# new patch'):
            build.verify_cache_manifest(self.root, '32', '6')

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
