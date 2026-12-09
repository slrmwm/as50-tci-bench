# AS50 TCI (bench, WATER ONLY) - one-time Windows installer (Windows 10/11, no administrator rights needed).
#
#   straight from GitHub, in PowerShell or the Command Prompt (cmd), one line:
#     powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor 3072; irm https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/windows/install.ps1 | iex"
#   from an unpacked release: double-click windows\install.cmd
#
# What it does
#   1. copies the program to %USERPROFILE%\as50_tci (AS50_HOME=... to change); logs in tci\logs are kept
#   2. Python 3: uses the one installed (py launcher or python.org install); if there is none, installs
#      Python for this user, no administrator rights: winget first, else the python.org installer
#      (newest 3.14.x that has a Windows installer, run silently)
#   3. pyserial in a private venv: %USERPROFILE%\as50_tci\venv
#   4. Start menu entries "AS50 TCI 실행" and "AS50 TCI 연습" (simulated pump), folder "AS50 TCI"
# Run it again to update. AS50_SRC_URL=<zip URL> installs another archive (a test build) instead of the
# v$Version tag; AS50_SRC_DIR=<folder> installs an unpacked copy (install.cmd sets it);
# AS50_UNINSTALL=1 removes the Start menu entries (uninstall.cmd sets it); AS50_NO_WINGET=1 skips winget
# and installs Python from python.org (used to test that path).
#
# The file is UTF-8 without a BOM: `irm | iex` decodes it by the server's charset, and install.cmd reads it
# with [IO.File]::ReadAllText (UTF-8). Do not run it with `powershell -File` on Windows PowerShell 5.1,
# which would read the Korean text in the ANSI code page.
# Everything is inside one script block, so `irm | iex` has the whole file before anything runs and
# nothing (variables, `return`) leaks into or closes the user's PowerShell window.

& {
  $Version = '0.7.2'
  $Repo = 'slrmwm/as50-tci-bench'
  $Dest = if ($env:AS50_HOME) { $env:AS50_HOME } else { Join-Path $env:USERPROFILE 'as50_tci' }
  $Menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'AS50 TCI'

  function Say([string]$m) { Write-Host "==> $m" -ForegroundColor Cyan }
  function Fail([string]$m) { Write-Host "오류: $m" -ForegroundColor Red; throw 'AS50_INSTALL_FAILED' }

  # Python 3.9+ that is a real install: the py launcher, python.org folders, or python on PATH, but not
  # the Microsoft Store placeholder in WindowsApps (it only opens the Store)
  function Find-Python {
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
      $p = & py -3 -c "import sys; print(sys.executable)" 2>$null
      if ($LASTEXITCODE -eq 0 -and $p) { $cands += "$p".Trim() }
    }
    $cands += @(Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe" `
                  -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
    $g = Get-Command python -ErrorAction SilentlyContinue
    if ($g -and $g.Source -notlike '*\WindowsApps\*') { $cands += $g.Source }
    foreach ($c in $cands) {
      & $c -c "import sys, venv; sys.exit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
      if ($LASTEXITCODE -eq 0) { return $c }
    }
    return $null
  }

  # Start menu shortcut with Unicode names and paths. WScript.Shell converts paths to the ANSI code page,
  # so on a Windows that is not Korean it cannot save "AS50 TCI 실행.lnk" (seen on an en-US machine);
  # the shell's own IShellLinkW does not. Fallback (Add-Type blocked): WScript.Shell under an ASCII name,
  # then rename.
  function New-Shortcut([string]$Lnk, [string]$Target, [string]$Arguments, [string]$Dir, [string]$Icon, [string]$Desc) {
    try {
      if (-not ('AS50Lnk' -as [type])) {
        Add-Type -ErrorAction Stop -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;
[ComImport, Guid("00021401-0000-0000-C000-000000000046")] class AS50ShellLink {}
[ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
interface IAS50ShellLinkW {
  void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder f, int n, IntPtr fd, int fl);
  void GetIDList(out IntPtr p);
  void SetIDList(IntPtr p);
  void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int n);
  void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string s);
  void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int n);
  void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string s);
  void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int n);
  void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string s);
  void GetHotkey(out short k);
  void SetHotkey(short k);
  void GetShowCmd(out int c);
  void SetShowCmd(int c);
  void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int n, out int i);
  void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string s, int i);
  void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string s, int r);
  void Resolve(IntPtr h, int f);
  void SetPath([MarshalAs(UnmanagedType.LPWStr)] string s);
}
[ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("0000010b-0000-0000-C000-000000000046")]
interface IAS50PersistFile {
  void GetClassID(out Guid g);
  [PreserveSig] int IsDirty();
  void Load([MarshalAs(UnmanagedType.LPWStr)] string f, uint m);
  void Save([MarshalAs(UnmanagedType.LPWStr)] string f, [MarshalAs(UnmanagedType.Bool)] bool r);
  void SaveCompleted([MarshalAs(UnmanagedType.LPWStr)] string f);
  void GetCurFile([MarshalAs(UnmanagedType.LPWStr)] out string f);
}
public static class AS50Lnk {
  public static void Make(string lnk, string target, string args, string dir, string icon, string desc) {
    IAS50ShellLinkW l = (IAS50ShellLinkW)new AS50ShellLink();
    l.SetPath(target); l.SetArguments(args); l.SetWorkingDirectory(dir); l.SetIconLocation(icon, 0); l.SetDescription(desc);
    ((IAS50PersistFile)l).Save(lnk, true);
  }
  public static string Read(string lnk) {
    IAS50ShellLinkW l = (IAS50ShellLinkW)new AS50ShellLink();
    ((IAS50PersistFile)l).Load(lnk, 0);
    StringBuilder t = new StringBuilder(1024), a = new StringBuilder(4096), d = new StringBuilder(1024);
    l.GetPath(t, t.Capacity, IntPtr.Zero, 0); l.GetArguments(a, a.Capacity); l.GetDescription(d, d.Capacity);
    return t + "|" + a + "|" + d;
  }
}
"@
      }
      [AS50Lnk]::Make($Lnk, $Target, $Arguments, $Dir, $Icon, $Desc)
    } catch {
      Write-Host "   (바로가기: 다른 방법으로 만듭니다: $($_.Exception.Message))"
      $tmp = Join-Path (Split-Path $Lnk) ('as50_tmp_' + [guid]::NewGuid().ToString('N') + '.lnk')
      $l = (New-Object -ComObject WScript.Shell).CreateShortcut($tmp)
      $l.TargetPath = $Target; $l.Arguments = $Arguments; $l.WorkingDirectory = $Dir
      $l.IconLocation = "$Icon,0"; $l.Description = $Desc; $l.Save()
      Move-Item -LiteralPath $tmp -Destination $Lnk -Force
    }
  }

  # python.org installer, per user, silent: the newest 3.14.x that has a Windows installer (a new
  # patch folder can hold only source files for a while), else a known good one
  function Install-PythonOrg {
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'amd64' }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
    $ProgressPreference = 'SilentlyContinue'
    $vers = @()
    try {
      $idx = (Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/' -ErrorAction Stop).Content
      $vers = [regex]::Matches($idx, 'href="(3\.14\.\d+)/"') | ForEach-Object { $_.Groups[1].Value } |
              Sort-Object { [int]($_.Split('.')[2]) } -Descending | Select-Object -First 4
    } catch { }
    $vers = @($vers) + '3.14.11'
    $exe = Join-Path ([IO.Path]::GetTempPath()) ('as50_python_' + [guid]::NewGuid().ToString('N') + '.exe')
    foreach ($v in $vers) {
      $url = "https://www.python.org/ftp/python/$v/python-$v-$arch.exe"
      try { Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $exe -ErrorAction Stop } catch { continue }
      Write-Host "   Python $v ($arch) 설치 중..."
      $p = Start-Process -FilePath $exe -Wait -PassThru -ArgumentList @('/quiet', 'InstallAllUsers=0', 'PrependPath=1',
             'Include_launcher=1', 'InstallLauncherAllUsers=0', 'Include_test=0', 'Include_doc=0', 'Include_tcltk=0', 'SimpleInstall=1')
      Remove-Item -Force $exe -ErrorAction SilentlyContinue
      if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { Write-Host "   Python 설치 프로그램 종료 코드 $($p.ExitCode)" }
      return (Find-Python)
    }
    return $null
  }

  function Install-Main {
    if ($env:AS50_UNINSTALL -eq '1') {
      if (Test-Path $Menu) { Remove-Item -Recurse -Force $Menu; Say "시작 메뉴 항목을 지웠습니다: $Menu" }
      else { Say '시작 메뉴 항목이 없습니다.' }
      Write-Host "프로그램과 기록까지 지우려면 이 폴더를 지우세요: $Dest  (기록은 $Dest\tci\logs)"
      return
    }

    # ---------------------------------------------------------------- 1. source and copy
    $src = $null
    if ($env:AS50_SRC_DIR -and (Test-Path (Join-Path $env:AS50_SRC_DIR 'tci\tci_as50.py'))) {
      $src = (Resolve-Path $env:AS50_SRC_DIR).Path
    }
    if (-not $src) {
      $tmp = Join-Path ([IO.Path]::GetTempPath()) ('as50_tci_' + [guid]::NewGuid().ToString('N'))
      New-Item -ItemType Directory -Path $tmp -ErrorAction Stop | Out-Null
      $url = if ($env:AS50_SRC_URL) { $env:AS50_SRC_URL } else { "https://github.com/$Repo/archive/refs/tags/v$Version.zip" }
      Say "AS50 TCI v$Version 내려받는 중 (github.com/$Repo)"
      [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072   # TLS 1.2
      $ProgressPreference = 'SilentlyContinue'    # the progress bar makes Invoke-WebRequest very slow on 5.1
      try {
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile (Join-Path $tmp 'src.zip') -ErrorAction Stop
        Expand-Archive -Path (Join-Path $tmp 'src.zip') -DestinationPath $tmp -ErrorAction Stop
      } catch { Fail "내려받기 실패: $($_.Exception.Message)" }
      $src = (Get-ChildItem -Path $tmp -Directory | Select-Object -First 1).FullName
      if (-not $src -or -not (Test-Path (Join-Path $src 'tci\tci_as50.py'))) { Fail '내려받은 파일에 tci\tci_as50.py가 없습니다.' }
    }
    $m = Select-String -Path (Join-Path $src 'tci\tci_as50.py') -Pattern '^__version__ = "([^"]+)"' | Select-Object -First 1
    $ver = if ($m) { $m.Matches[0].Groups[1].Value } else { '?' }

    $same = $false
    if (Test-Path $Dest) { $same = ((Resolve-Path $src).Path.TrimEnd('\') -eq (Resolve-Path $Dest).Path.TrimEnd('\')) }
    if ($same) {
      Say "설치 폴더에서 실행 중: $Dest (v$ver)"
    } else {
      Say "프로그램 복사: $Dest (v$ver)"
      # robocopy merges into an existing folder and leaves files it does not copy (tci\logs, venv) alone
      robocopy $src $Dest /E /XD .git .git.nosync .github __pycache__ logs venv /XF .DS_Store /NFL /NDL /NJH /NJS /NP | Out-Null
      if ($LASTEXITCODE -ge 8) { Fail "복사 실패 (robocopy $LASTEXITCODE)" }
    }

    # ---------------------------------------------------------------- 2. Python
    $py = Find-Python
    if (-not $py -and $env:AS50_NO_WINGET -ne '1' -and (Get-Command winget -ErrorAction SilentlyContinue)) {
      Say 'Python이 없어서 winget으로 설치합니다 (이 사용자만, 관리자 권한 없이). 몇 분 걸립니다.'
      foreach ($id in 'Python.Python.3.14', 'Python.Python.3.13') {
        winget install --exact --id $id --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
        $py = Find-Python
        if ($py) { break }
      }
    }
    if (-not $py) {
      Say 'Python을 python.org에서 받아 설치합니다 (이 사용자만, 관리자 권한 없이). 몇 분 걸립니다.'
      $py = Install-PythonOrg
    }
    if (-not $py) { Fail 'Python을 설치하지 못했습니다. https://www.python.org/downloads/ 에서 Python을 설치한 뒤 이 명령을 다시 실행하세요.' }
    Write-Host "   python: $py"

    # ---------------------------------------------------------------- 3. pyserial in a private venv
    $vpy = Join-Path $Dest 'venv\Scripts\python.exe'
    $ok = $false
    if (Test-Path $vpy) { & $vpy -c "import serial" 2>$null; $ok = ($LASTEXITCODE -eq 0) }
    if (-not $ok) {
      Say "pyserial 설치: $Dest\venv (인터넷 필요)"
      if (Test-Path (Join-Path $Dest 'venv')) { Remove-Item -Recurse -Force (Join-Path $Dest 'venv') }
      & $py -m venv (Join-Path $Dest 'venv')
      if ($LASTEXITCODE -ne 0 -or -not (Test-Path $vpy)) { Fail 'venv를 만들지 못했습니다.' }
      & $vpy -m pip install --quiet --disable-pip-version-check pyserial
      if ($LASTEXITCODE -ne 0) { Fail 'pyserial 설치 실패 (인터넷 연결을 확인하세요).' }
    }

    # ---------------------------------------------------------------- 4. Start menu entries
    New-Item -ItemType Directory -Force -Path $Menu | Out-Null
    $launcher = Join-Path $Dest 'windows\run_bench_windows.py'
    foreach ($e in @(@('AS50 TCI 실행', '', 'Baxter AS50 벤치 TCI (물 시험 전용, 환자 사용 금지)'),
                     @('AS50 TCI 연습', ' --sim', '가상 펌프(시뮬레이터)로 AS50 TCI 연습, 펌프 없이'))) {
      New-Shortcut -Lnk (Join-Path $Menu ($e[0] + '.lnk')) -Target $vpy -Arguments ('"' + $launcher + '"' + $e[1]) `
                   -Dir (Join-Path $Dest 'tci') -Icon (Join-Path $Dest 'windows\as50-tci.ico') -Desc $e[2]
    }

    # ---------------------------------------------------------------- check
    Say '확인'
    & $vpy -c "import serial, sys; print('   python', sys.version.split()[0], '/ pyserial', serial.__version__)"
    $v = & $vpy (Join-Path $Dest 'tci\tci_as50.py') --version
    Write-Host "   $v"
    $ports = & $vpy -c "from serial.tools import list_ports; print('\n'.join('   %s  %s' % (p.device, p.description) for p in list_ports.comports()))"
    if ($ports) { Write-Host '   COM 포트:'; $ports | ForEach-Object { Write-Host $_ } }
    else { Write-Host '   COM 포트: 없음 (USB-RS232 어댑터를 꽂으면 보입니다)' }
    Write-Host ''
    Write-Host '설치 끝. 시작 메뉴(Windows 키)에서 AS50을 찾아 「AS50 TCI 실행」 또는 「AS50 TCI 연습」(가상 펌프)을 누르세요.' -ForegroundColor Green
    Write-Host "직접 실행: `"$vpy`" `"$launcher`"   (연습: 끝에 --sim)"
    Write-Host "기록: $Dest\tci\logs"
  }

  try { Install-Main }
  catch {
    if ("$($_.Exception.Message)" -ne 'AS50_INSTALL_FAILED') { Write-Host "오류: $($_.Exception.Message)" -ForegroundColor Red }
    Write-Host '설치를 마치지 못했습니다. 위 메시지를 확인한 뒤 다시 실행하세요.' -ForegroundColor Red
  }
}
