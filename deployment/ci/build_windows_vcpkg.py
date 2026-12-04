#!/usr/bin/env python3
"""Prepare static Windows SDK packages, or build FastECU from a prepared cache."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'deployment'))
import release_assets

VCPKG_COMMIT = 'a7ec8170916d8c01ce1efc151de2b36aec45702b'
GCC_TAG = '15.2.0-rt_v13-rev1'
GCC_ASSETS = {
    '32': ('i686-15.2.0-release-posix-dwarf-msvcrt-rt_v13-rev1.7z',
           '5ca81788dfede89c76d0ce0b55d73aa305c1583a974c4036c238d94d00bffb37', 'mingw32', 'i686'),
    '64': ('x86_64-15.2.0-release-posix-seh-msvcrt-rt_v13-rev1.7z',
           'cd21f5b1fd07ca87aa02c6c48537eb8791a441393ca03f1b88ebce53987512c1', 'mingw64', 'x86_64'),
}
QT_VERSIONS = {'5': '5.15.19', '6': '6.12.0'}

# The pinned Qt 5 port unconditionally fixes both Makefiles, even when the
# overlay triplet requests only Release. Patch the recipe before Vcpkg hashes
# and builds it; do not mutate installed files after binary-cache restoration.
QT5_RECIPE = 'ports/qt5-base/cmake/qt_build_submodule.cmake'
QT5_ORIGINAL = (
    '    qt_fix_makefile_install("${CURRENT_BUILDTREES_DIR}/${TARGET_TRIPLET}-dbg/")\n'
    '    qt_fix_makefile_install("${CURRENT_BUILDTREES_DIR}/${TARGET_TRIPLET}-rel/")\n'
)
QT5_FIXED = (
    '    if(NOT DEFINED VCPKG_BUILD_TYPE OR VCPKG_BUILD_TYPE STREQUAL "debug")\n'
    '        qt_fix_makefile_install("${CURRENT_BUILDTREES_DIR}/${TARGET_TRIPLET}-dbg/")\n'
    '    endif()\n'
    '    if(NOT DEFINED VCPKG_BUILD_TYPE OR VCPKG_BUILD_TYPE STREQUAL "release")\n'
    '        qt_fix_makefile_install("${CURRENT_BUILDTREES_DIR}/${TARGET_TRIPLET}-rel/")\n'
    '    endif()\n'
)


def patch_qt5_recipe(vcpkg):
    path = vcpkg / QT5_RECIPE
    text = path.read_text(encoding='utf-8')
    if text.count(QT5_ORIGINAL) != 1:
        raise ValueError(f'Unexpected pinned Qt 5 recipe: {path}')
    path.write_text(text.replace(QT5_ORIGINAL, QT5_FIXED), encoding='utf-8', newline='\n')


def recipe_patches(qt):
    # Qt 6 never sees the Qt 5-only patch, and its cache identity stays separate.
    if qt == '5':
        return {QT5_RECIPE: hashlib.sha256(QT5_FIXED.encode('utf-8')).hexdigest()}
    return {}


def run(args, cwd=None, env=None, capture=False, timeout=None, expected=0, echo_output=True):
    args = [str(x) for x in args]
    print('+', subprocess.list2cmdline(args), flush=True)
    result = subprocess.run(args, cwd=cwd, env=env, text=True,
                            stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.STDOUT if capture else None, timeout=timeout)
    if capture and echo_output:
        print(result.stdout, end='', flush=True)
    if result.returncode != expected:
        raise subprocess.CalledProcessError(result.returncode, args, output=result.stdout)
    return result.stdout.strip() if capture else None


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def triplet_name(arch):
    return {'32': 'x86-mingw-static', '64': 'x64-mingw-static'}[arch]


def triplet_text(arch, qt):
    platform = {'32': 'x86', '64': 'x64'}[arch]
    text = (f'set(VCPKG_TARGET_ARCHITECTURE {platform})\n'
            'set(VCPKG_CRT_LINKAGE dynamic)\n'
            'set(VCPKG_LIBRARY_LINKAGE static)\n'
            'set(VCPKG_ENV_PASSTHROUGH_UNTRACKED PATH)\n'
            'set(VCPKG_CMAKE_SYSTEM_NAME MinGW)\n'
            'set(VCPKG_BUILD_TYPE release)\n')
    if qt == '5':
        text += ('set(VCPKG_C_FLAGS "-DWINVER=0x0601 -D_WIN32_WINNT=0x0601")\n'
                 'set(VCPKG_CXX_FLAGS "-DWINVER=0x0601 -D_WIN32_WINNT=0x0601")\n')
    return text


def packages(qt):
    if qt == '5':
        return ['qt5-base[core,openssl]', 'qt5-charts', 'qt5-serialport',
                'qt5-remoteobjects', 'qt5-websockets', 'openssl']
    return ['qtbase[core,gui,widgets,network,openssl,opengl,thread,concurrent,png,jpeg,freetype]',
            'qtcharts[core]', 'qtserialport[core]', 'qtremoteobjects[core]',
            'qtwebsockets[core]', 'openssl']


def compiler_env(bin_dir):
    env = os.environ.copy()
    # Do not let the runner's preinstalled Qt, Vcpkg or another GCC select an ABI.
    for key in ('CC', 'CXX', 'QMAKESPEC', 'QMAKEFEATURES', 'QTDIR', 'QT_PLUGIN_PATH',
                'QML2_IMPORT_PATH', 'QT_QPA_PLATFORM', 'CMAKE_PREFIX_PATH', 'PKG_CONFIG_PATH', 'PKG_CONFIG_LIBDIR',
                'VCPKG_ROOT', 'VCPKG_DEFAULT_TRIPLET', 'VCPKG_DEFAULT_HOST_TRIPLET',
                'VCPKG_OVERLAY_PORTS', 'VCPKG_OVERLAY_TRIPLETS', 'VCPKG_CHAINLOAD_TOOLCHAIN_FILE'):
        env.pop(key, None)
    blocked = re.compile(r'(?:^|[\\/])(?:msys2|msys64|cygwin(?:64)?|mingw32|mingw64|ucrt64|clang64|clangarm64)(?:[\\/]|$)|[\\/]git[\\/]usr[\\/]bin', re.I)
    paths = [p for p in env.get('PATH', '').split(os.pathsep) if p and not blocked.search(p)]
    env['PATH'] = os.pathsep.join([str(bin_dir), *paths])
    return env


def provision_compiler(work, arch):
    name, digest, folder, machine = GCC_ASSETS[arch]
    dest = work / ('gcc' + arch)
    archive = work / name
    if not archive.exists():
        run(['curl.exe', '--fail', '--location', '--retry', '3', '--proto', '=https',
             '--proto-redir', '=https', '--output', archive,
             f'https://github.com/niXman/mingw-builds-binaries/releases/download/{GCC_TAG}/{name}'])
    if sha256(archive) != digest:
        raise ValueError(f'Compiler archive SHA-256 mismatch: {name}')
    bin_dir = dest / folder / 'bin'
    if not (bin_dir / 'g++.exe').is_file():
        dest.mkdir(exist_ok=True)
        seven = shutil.which('7z.exe') or r'C:\Program Files\7-Zip\7z.exe'
        run([seven, 'x', '-y', f'-o{dest}', archive])
    env = compiler_env(bin_dir)
    for tool in ('g++.exe', f'{machine}-w64-mingw32-g++.exe', 'mingw32-make.exe', 'objdump.exe'):
        if not (bin_dir / tool).is_file():
            raise FileNotFoundError(bin_dir / tool)
    if run([bin_dir / 'g++.exe', '-dumpmachine'], env=env, capture=True) != machine + '-w64-mingw32':
        raise ValueError('Wrong compiler architecture')
    if run([bin_dir / 'g++.exe', '-dumpfullversion'], env=env, capture=True) != '15.2.0':
        raise ValueError('Wrong compiler version')
    return bin_dir, env


def install_command(vcpkg, overlay, arch, qt, require_cache):
    name = triplet_name(arch)
    args = [vcpkg / 'vcpkg.exe', 'install', *packages(qt), '--classic',
            '--triplet=' + name, '--host-triplet=' + name, '--overlay-triplets=' + str(overlay),
            '--clean-buildtrees-after-build', '--clean-packages-after-build']
    if require_cache:
        args.append('--only-binarycaching')
    return args


MANIFEST_NAME = 'sdk-manifest.json'


def cache_manifest(cache, arch, qt):
    archives = {p.relative_to(cache).as_posix(): sha256(p)
                for p in sorted(cache.rglob('*.zip')) if p.is_file()}
    if not archives:
        raise ValueError('Prepared SDK binary cache contains no package archives')
    return {'schema': 1, 'qt': QT_VERSIONS[qt], 'arch': arch,
            'vcpkg': VCPKG_COMMIT, 'gcc_sha256': GCC_ASSETS[arch][1],
            'triplet': triplet_text(arch, qt), 'requested_ports': packages(qt),
            'recipe_patches': recipe_patches(qt), 'packages': archives}


def write_cache_manifest(cache, arch, qt):
    manifest = cache_manifest(cache, arch, qt)
    (cache / MANIFEST_NAME).write_text(json.dumps(manifest, sort_keys=True, indent=2) + '\n',
                                      encoding='utf-8')


def verify_cache_manifest(cache, arch, qt):
    manifest = json.loads((cache / MANIFEST_NAME).read_text(encoding='utf-8'))
    if manifest != cache_manifest(cache, arch, qt):
        raise ValueError('Prepared SDK cache is incompatible or its package hashes differ')


def configure_qmake(prefix, qt, env):
    # Match the pinned Vcpkg port's vcpkg_qmake_configure procedure: expand
    # its release template with the current target/host installed prefix.
    # A bare qmake -query can resolve the relocated tools directory instead.
    tools = prefix / 'tools' / ('qt5' if qt == '5' else 'Qt6')
    qmake = tools / 'bin' / 'qmake.exe'
    if not qmake.is_file():
        raise FileNotFoundError(qmake)
    template = tools / 'qt_release.conf'
    content = template.read_text(encoding='utf-8-sig')
    # Both host and target are the same native triplet in this workflow.
    for key in ('CURRENT_INSTALLED_DIR', 'CURRENT_HOST_INSTALLED_DIR'):
        content = content.replace('${' + key + '}', prefix.as_posix())
    if re.search(r'\$\{[^}]+\}|@[A-Za-z_][A-Za-z0-9_]*@', content):
        raise ValueError(f'Unresolved variable in {template}')
    conf = qmake.parent / 'qt.conf'
    conf.write_text(content, encoding='utf-8')
    env['PATH'] = os.pathsep.join([str(qmake.parent), str(prefix / 'bin'), env['PATH']])
    def query(key):
        # Qt 5 recognizes -query only as the leading mode argument.
        return run([qmake, '-query', '-qtconf', conf, key], env=env, capture=True)
    if query('QT_VERSION') != QT_VERSIONS[qt]:
        raise ValueError('Unexpected Qt version')
    expected = {'QT_INSTALL_PREFIX': prefix,
                'QT_INSTALL_LIBS': prefix / 'lib',
                'QT_INSTALL_HEADERS': prefix / 'include' / ('qt5' if qt == '5' else 'Qt6')}
    for key, path in expected.items():
        actual = query(key)
        if Path(actual).resolve() != path.resolve() or not path.is_dir():
            raise ValueError(f'{key}: expected {path}, got {actual}')
    return qmake


def install_sdk(work, cache, arch, qt, env, require_cache):
    vcpkg = work / 'v'
    if not (vcpkg / '.git').is_dir():
        vcpkg.mkdir(exist_ok=True)
        run(['git', 'init', vcpkg])
        run(['git', 'config', 'core.longpaths', 'true'], cwd=vcpkg)
        run(['git', 'remote', 'add', 'origin', 'https://github.com/microsoft/vcpkg.git'], cwd=vcpkg)
        run(['git', 'fetch', '--depth=1', 'origin', VCPKG_COMMIT], cwd=vcpkg)
        run(['git', 'checkout', '--detach', 'FETCH_HEAD'], cwd=vcpkg)
    if run(['git', 'rev-parse', 'HEAD'], cwd=vcpkg, capture=True) != VCPKG_COMMIT:
        raise ValueError('Unexpected Vcpkg revision')
    if qt == '5':
        patch_qt5_recipe(vcpkg)
    run(['cmd.exe', '/d', '/c', 'bootstrap-vcpkg.bat', '-disableMetrics'], cwd=vcpkg, env=env)
    name = triplet_name(arch)
    overlay = work / 'triplets'
    overlay.mkdir(exist_ok=True)
    (overlay / (name + '.cmake')).write_text(triplet_text(arch, qt), encoding='ascii')
    cache.mkdir(parents=True, exist_ok=True)
    env.update(VCPKG_ROOT=str(vcpkg), VCPKG_DEFAULT_TRIPLET=name,
               VCPKG_DEFAULT_HOST_TRIPLET=name, VCPKG_DISABLE_METRICS='1',
               VCPKG_BINARY_SOURCES=f'clear;files,{cache},' + ('read' if require_cache else 'readwrite'),
               VCPKG_MAX_CONCURRENCY='2')
    run(install_command(vcpkg, overlay, arch, qt, require_cache), cwd=vcpkg, env=env)
    prefix = vcpkg / 'installed' / name
    qmake = configure_qmake(prefix, qt, env)
    for module in ('Core', 'Gui', 'Widgets', 'Xml', 'Charts', 'SerialPort', 'RemoteObjects', 'WebSockets'):
        path = prefix / 'lib' / f'libQt{qt}{module}.a'
        if not path.is_file():
            raise FileNotFoundError(path)
    if not (prefix / 'lib/libcrypto.a').is_file():
        raise FileNotFoundError(prefix / 'lib/libcrypto.a')
    return prefix, qmake


def build_qmake(qmake, compiler, env, project, build, target, flags=()):
    build.mkdir(parents=True, exist_ok=False)
    run([qmake, '-qtconf', qmake.parent / 'qt.conf', '-spec', 'win32-g++', project, 'CONFIG+=release',
         'CONFIG-=debug_and_release', 'CONFIG+=c++17', 'CONFIG+=static', *flags], cwd=build, env=env)
    run([compiler / 'mingw32-make.exe', '-j2'], cwd=build, env=env)
    candidates = [p for p in build.rglob(target + '.exe') if p.is_file()]
    if len(candidates) != 1:
        raise ValueError(f'Expected exactly one {target}.exe, found {len(candidates)}')
    return candidates[0]


def dll_imports(objdump_text):
    return sorted(set(re.findall(r'^\s*DLL Name:\s*(\S+)\s*$', objdump_text, re.M | re.I)), key=str.lower)


def validate_imports(imports, system_dir, legacy):
    if not imports:
        raise ValueError('No PE imports found')
    for name in imports:
        if not re.fullmatch(r'[A-Za-z0-9_.-]+\.dll', name, re.I):
            raise ValueError(f'Unexpected DLL name: {name}')
        low = name.lower()
        if low.startswith(('qt5', 'qt6', 'libcrypto', 'libssl', 'libgcc', 'libstdc++', 'libwinpthread', 'vcruntime', 'msvcp1')):
            raise ValueError(f'Unexpected runtime DLL import: {name}')
        if legacy and (low == 'ucrtbase.dll' or low.startswith('api-ms-win-crt-')):
            raise ValueError(f'Legacy build depends on UCRT: {name}')
        if low.startswith(('api-ms-win-', 'ext-ms-win-')):
            continue
        # All non-API-set imports must be system libraries, not SDK DLLs.
        if not (system_dir / name).is_file():
            raise ValueError(f'Non-system DLL import: {name}')


def audit_exe(exe, arch, qt, compiler, env):
    with exe.open('rb') as stream:
        release_assets.check_pe(stream, arch)
    imports = run([compiler / 'objdump.exe', '-p', exe], env=env, capture=True, echo_output=False)
    system = Path(os.environ['SystemRoot']) / ('SysWOW64' if arch == '32' else 'System32')
    dlls = dll_imports(imports)
    print(f'{exe.name}: ' + ', '.join(dlls), flush=True)
    validate_imports(dlls, system, qt == '5')
    if qt == '5':
        # Detect a few unambiguously newer direct imports. This is not a full
        # Windows 7 export/loader check; the actual VM test remains required.
        newer = {'GetSystemTimePreciseAsFileTime', 'WaitOnAddress', 'WakeByAddressAll',
                 'WakeByAddressSingle', 'GetOverlappedResultEx', 'GetCurrentThreadStackLimits',
                 'GetDpiForWindow', 'SetThreadDescription', 'IsWow64Process2', 'CreateFile2'}
        direct = set(re.findall(r'^\s*[0-9a-fA-F]+\s+[0-9]+\s+(\w+)\s*$', imports, re.M))
        incompatible = sorted(newer & direct)
        if incompatible:
            raise ValueError('Post-Windows-7 direct imports: ' + ', '.join(incompatible))
    return imports


def package(exe, helper, output, qt, arch):
    output.mkdir(parents=True, exist_ok=True)
    path = output / f'FastECU-{release_assets.version()}-win{arch}-qt{qt}.zip'
    # Use the same portable file layout as the established MXE release.
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.write(exe, 'FastECU.exe')
        z.write(ROOT / 'LICENSE', 'LICENSE')
        if helper is not None:
            z.write(helper, 'j2534_bridge/j2534_bridge_host.exe')
    release_assets.verify_windows(path, arch)
    print(f'{sha256(path)}  {path.name}', flush=True)
    return path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--qt', required=True, choices=('5', '6'))
    p.add_argument('--arch', required=True, choices=('32', '64'))
    p.add_argument('--work-root', required=True, type=Path)
    p.add_argument('--cache', required=True, type=Path)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare-sdk', action='store_true', help='build SDK packages only')
    mode.add_argument('--require-cache', action='store_true', help='restore packages only, then build FastECU')
    p.add_argument('--output', type=Path)
    args = p.parse_args()
    if args.require_cache and args.output is None:
        p.error('--require-cache requires --output')
    if os.name != 'nt' or sys.maxsize <= 2**32 or sys.version_info < (3, 11):
        p.error('Run on 64-bit Windows with 64-bit Python 3.11+')
    work, cache = (x.resolve() for x in (args.work_root, args.cache))
    if work == cache or work in cache.parents or cache in work.parents:
        p.error('Work directory and cache must be separate')
    if args.require_cache:
        verify_cache_manifest(cache, args.arch, args.qt)
    # A short, dedicated empty work root prevents path-length issues and stale SDKs.
    work.mkdir(parents=True, exist_ok=False)
    compiler, env = provision_compiler(work, args.arch)
    prefix, qmake = install_sdk(work, cache, args.arch, args.qt, env, args.require_cache)
    if args.prepare_sdk:
        write_cache_manifest(cache, args.arch, args.qt)
        print('PASS: prepared SDK package cache; FastECU not built.', flush=True)
        return
    output = args.output.resolve()
    exe = build_qmake(qmake, compiler, env, ROOT / 'FastECU.pro', work / 'app', 'FastECU',
                      ('CONFIG+=fastecu_vcpkg', 'FASTECU_VCPKG_PREFIX=' + prefix.as_posix()))
    # Native Qt smoke and two existing native tests; no ECU required.
    for spec, target in [('tests/user_paths_test.pro', 'user_paths_test'),
                         ('tests/ecu_logger/xml_test.pro', 'ecu_logger_xml_test')]:
        test = build_qmake(qmake, compiler, env, ROOT / spec, work / target, target,
                           ('QMAKE_LFLAGS+=-static -static-libgcc -static-libstdc++',))
        run([test], env=env, timeout=120)
    output.mkdir(parents=True, exist_ok=True)
    report = audit_exe(exe, args.arch, args.qt, compiler, env)
    helper = None
    if args.arch == '64':
        x86, x86_env = provision_compiler(work, '32')
        helper = work / 'j2534_bridge_host.exe'
        bridge = ROOT / 'serial_port/j2534_bridge'
        flags = ['-DWINVER=0x0601', '-D_WIN32_WINNT=0x0601'] if args.qt == '5' else []
        run([x86 / 'g++.exe', '-std=c++17', '-O2', '-static', '-static-libgcc', '-static-libstdc++',
             *flags, bridge / 'host_main.cpp', bridge / 'j2534_bridge_protocol.cpp', '-o', helper], env=x86_env)
        report += '\nJ2534 x86 helper:\n' + audit_exe(helper, '32', args.qt, x86, x86_env)
    (output / 'pe-imports.txt').write_text(report, encoding='utf-8')
    # Launch from an isolated portable layout, with no toolchain/SDK DLLs on PATH.
    stage = work / 'smoke'
    stage.mkdir()
    app = stage / 'FastECU.exe'
    shutil.copyfile(exe, app)
    clean_env = env.copy()
    win = Path(os.environ['SystemRoot'])
    clean_env['PATH'] = os.pathsep.join(str(p) for p in (win / 'System32', win))
    clean_env['QT_QPA_PLATFORM'] = 'windows'
    run([app, '--help'], cwd=stage, env=clean_env, timeout=60)
    if helper is not None:
        host = stage / 'j2534_bridge_host.exe'
        shutil.copyfile(helper, host)
        run([host], cwd=stage, env=clean_env, timeout=30, expected=1)
    package(exe, helper, output, args.qt, args.arch)
    print('PASS: native Windows build, Qt tests, static PE imports, clean-path startup and ZIP.', flush=True)
    print('Windows 7 VM compatibility and ECU hardware tests: NOT_RUN.', flush=True)


if __name__ == '__main__':
    main()
