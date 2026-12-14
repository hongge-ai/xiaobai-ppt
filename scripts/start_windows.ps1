[CmdletBinding()]
param([switch]$Core, [switch]$Stop, [switch]$Unregister, [switch]$Repair, [switch]$NoBrowser, [switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = $OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$env:PYTHONUTF8 = '1'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

function Find-Uv {
    $command = Get-Command uv.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    foreach ($dir in @("$env:USERPROFILE\.local\bin", "$env:LOCALAPPDATA\uv\bin", "$env:USERPROFILE\.cargo\bin")) {
        $candidate = Join-Path $dir 'uv.exe'
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $env:Path = "$dir;$env:Path"
            return $candidate
        }
    }
}

try {
    $uv = Find-Uv
    if (!$uv -and !$CheckOnly -and !$Stop) {
        Write-Host '正在安装 uv…'
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            & { irm https://astral.sh/uv/install.ps1 | iex }
        } catch {
            Write-Warning $_.Exception.Message
        }
        $env:Path += ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
        $uv = Find-Uv
        if (!$uv) { throw '安装 uv 失败。请检查网络，或运行 winget install --id astral-sh.uv 后重新启动。' }
    }
    if ($uv) {
        & $uv --version
        if ($LASTEXITCODE) { throw 'uv 无法运行，请重新安装 uv。' }
    } else {
        Write-Host '尚未安装 uv，正常启动时将自动安装。'
    }

    $python = Join-Path $root '.venv\Scripts\python.exe'
    if ($CheckOnly -or $Stop) {
        Write-Host '环境检查完成。'
        if (!(Test-Path -LiteralPath $python)) {
            Write-Host '项目环境尚未创建，正常启动时将自动准备。'
            exit 0
        }
    } else {
        $env:UV_PROJECT_ENVIRONMENT = Join-Path $root '.venv'
    }
    $options = @()
    if ($Stop) { $options += '--stop' }
    if ($Unregister) { $options += '--unregister' }
    if ($Core) { $options += '--core' }
    if ($Repair) { $options += '--repair' }
    if ($CheckOnly) { $options += '--check-only' }
    if ($NoBrowser) { $options += '--no-browser' }
    if ($uv) { $options += @('--uv', $uv) }
    if ((Test-Path -LiteralPath $python) -and !$Repair) {
        & $python scripts/launch_workbench.py @options
    } else {
        & $uv run --no-project --python 3.14 scripts/launch_workbench.py @options
    }
    exit $LASTEXITCODE
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
