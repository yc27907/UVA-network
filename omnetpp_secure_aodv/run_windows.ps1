param(
  [string]$Tools='G:\workbuddy-ai\2026-09-29-08-10-27\manet-lab\tools',
  [string]$Config='All',
  [switch]$Qtenv,
  [switch]$SkipBuild
)
$ErrorActionPreference='Stop'
$om=("$Tools/omnetpp-6.2.0").Replace('\','/')
$inet=("$Tools/inet4.5/src").Replace('\','/')
$clang="$om/tools/win32.x86_64/clang64/bin"
$env:PATH="$om/bin;$inet;$clang;$env:PATH"
$env:OMNETPP_IMAGE_PATH="$om/images;$inet/../images"
$env:MPLBACKEND="Agg"
$env:PYTHONUTF8=1
$cases=@('Baseline_Clean','Case1_ExternalSpoofDefense','Case2a_SeqVerifyDisproof','Case2b_BlackholeNoDefense','Case2b_BlackholeDefense')
if ($Qtenv -and $Config -eq 'All') { $Config=$cases[-1] }
if ($Config -ne 'All' -and $Config -notin $cases) { throw "Unknown config: $Config" }
Push-Location "$PSScriptRoot/src"
try {
  New-Item -Force -Type Directory ../out,../simulations/results | Out-Null
  $env:MPLCONFIGDIR="$PSScriptRoot/out/mpl"
  if (!$SkipBuild) {
    if (!(Test-Path SecureAodvPackets_m.h) -or !(Test-Path SecureAodvPackets_m.cc) -or (Get-Item SecureAodvPackets.msg).LastWriteTime -gt (Get-Item SecureAodvPackets_m.h).LastWriteTime) {
      & "$om/bin/opp_msgtool.exe" -s _m.cc "-I$inet" SecureAodvPackets.msg
      if ($LASTEXITCODE) { throw 'Message generation failed' }
    }
    $sources=(Get-ChildItem *.cc).Name
    $objects=foreach ($src in $sources) {
      $obj="../out/$src.o"
      $latest=(Get-ChildItem $src,*.h | Sort-Object LastWriteTime -Descending | Select-Object -First 1).LastWriteTime
      if (!(Test-Path $obj) -or (Get-Item $obj).LastWriteTime -lt $latest) {
        & "$clang/clang++.exe" -std=c++17 -DNDEBUG -DINET_IMPORT "-I$inet" "-I$om/include" -c $src -o $obj
        if ($LASTEXITCODE) { throw "Compilation failed: $src" }
      }
      $obj
    }
    & "$clang/clang++.exe" -shared @objects "-L$inet" "-L$om/lib" -lINET -loppsim -loppenvir -loppcommon -o ../out/libcorridor.dll
    if ($LASTEXITCODE) { throw 'Compilation failed' }
  }
  Set-Location ../simulations
  $argsBase=@('-n',"..;$inet",'-l',"$inet/INET",'-l','../out/corridor')
  if ($Qtenv) {
    # Keep GUI experiments from overwriting the batch evidence.
    New-Item -Force -Type Directory ../out/gui/results | Out-Null
    Copy-Item omnetpp.ini ../out/gui/
    Set-Location ../out/gui
    & "$om/bin/opp_run.exe" -u Qtenv -c $Config -r 0 -n "../..;$inet" -l "$inet/INET" -l ../corridor omnetpp.ini
    if ($LASTEXITCODE) { throw 'Qtenv failed' }
    return
  }
  if ($Config -ne 'All') { $cases=@($Config) }
  & "$clang/python.exe" ../scripts/verify_topology_geometry.py
  if ($LASTEXITCODE) { throw 'Topology mismatch' }
  foreach ($name in $cases) {
    Write-Host "Running $name"
    & "$om/bin/opp_run.exe" -u Cmdenv -c $name @argsBase omnetpp.ini > "results/$name.log" 2>&1
    if ($LASTEXITCODE) {
      Get-Content "results/$name.log" -Tail 15
      throw "Failed: $name ($LASTEXITCODE)"
    }
  }
  if ($Config -eq 'All') {
    & "$clang/python.exe" ../scripts/analyze_omnet_results.py --results-dir results
    if ($LASTEXITCODE) { throw 'Analysis failed' }
    & "$clang/python.exe" ../scripts/verify_cases.py
    if ($LASTEXITCODE) { throw 'Case validation failed' }
  }
} finally { Pop-Location }
