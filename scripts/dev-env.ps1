# Dot-source in a development shell. No machine or user settings are changed.
$twBuild = Join-Path (Split-Path -Parent $PSScriptRoot) 'build'
$twTemp = Join-Path $twBuild 'temp'
New-Item -ItemType Directory -Force -Path $twTemp, (Join-Path $twBuild 'downloads') -ErrorAction Stop | Out-Null
$env:TEMP = $env:TMP = $env:TMPDIR = $twTemp
${env:UE-ZenDataPath} = Join-Path $twBuild 'zen'
$env:TRUMANWORLD_UE_USER_DIR = Join-Path $twBuild 'automation\TrumanWorldUE'
