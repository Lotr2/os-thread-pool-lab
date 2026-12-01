$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path "$PSScriptRoot/build" | Out-Null
& g++ -std=c++20 -O2 -Wall -Wextra -Wpedantic -pthread "$PSScriptRoot/src/main.cpp" -o "$PSScriptRoot/build/pool_lab.exe" -lpsapi
if ($LASTEXITCODE -ne 0) { throw 'C++ compilation failed' }
Write-Host 'Built build/pool_lab.exe'
