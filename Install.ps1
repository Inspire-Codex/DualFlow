[CmdletBinding()]
param(
    [string]$SourceDirectory = (Join-Path $PSScriptRoot 'dist\DualFlow'),
    [switch]$SkipLaunch
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Assert-SafeDirectory([string]$Path, [string]$ExpectedParent) {
    $resolved = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    $parent = [IO.Path]::GetFullPath($ExpectedParent).TrimEnd('\')
    if (-not $resolved.StartsWith($parent + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "目标目录超出允许范围：$resolved"
    }
    if (Test-Path -LiteralPath $resolved -PathType Container) {
        $item = Get-Item -LiteralPath $resolved -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "拒绝重解析点目录：$resolved" }
    }
    return $resolved
}

$source = [IO.Path]::GetFullPath($SourceDirectory)
$sourceExe = Join-Path $source 'DualFlow.exe'
if (-not (Test-Path -LiteralPath $sourceExe -PathType Leaf)) {
    throw "未找到 onedir 程序：$sourceExe；请先运行 build_windows.bat。"
}

$programsRoot = Join-Path $env:LOCALAPPDATA 'Programs'
$installRoot = Assert-SafeDirectory (Join-Path $programsRoot 'DualFlow') $programsRoot
$dataRoot = Assert-SafeDirectory (Join-Path $env:LOCALAPPDATA 'DualFlow') $env:LOCALAPPDATA
$backupRoot = Join-Path $dataRoot ('backups\install-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $programsRoot,$dataRoot,$backupRoot -Force | Out-Null

Get-Process -Name DualFlow -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 500

$staging = Assert-SafeDirectory (Join-Path $programsRoot ('DualFlow.new-' + [guid]::NewGuid().ToString('N'))) $programsRoot
New-Item -ItemType Directory -Path $staging | Out-Null
try {
    Copy-Item -Path (Join-Path $source '*') -Destination $staging -Recurse -Force
    if (-not (Test-Path -LiteralPath (Join-Path $staging 'DualFlow.exe') -PathType Leaf)) {
        throw '暂存目录缺少 DualFlow.exe。'
    }
    if (Test-Path -LiteralPath $installRoot) {
        Copy-Item -LiteralPath $installRoot -Destination (Join-Path $backupRoot 'previous-install') -Recurse -Force
        Remove-Item -LiteralPath $installRoot -Recurse -Force
    }
    Move-Item -LiteralPath $staging -Destination $installRoot
}
catch {
    if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
    throw
}

$installedExe = Join-Path $installRoot 'DualFlow.exe'
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
New-Item -Path $runKey -Force | Out-Null
Set-ItemProperty -LiteralPath $runKey -Name DualFlow -Value ('"' + $installedExe + '" --tray')

$shell = New-Object -ComObject WScript.Shell
$desktop = [Environment]::GetFolderPath('Desktop')
$startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
$shortcutPaths = @((Join-Path $desktop 'DualFlow.lnk'), (Join-Path $startMenu 'DualFlow.lnk'))
foreach ($shortcutPath in $shortcutPaths) {
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $installedExe
    $shortcut.Arguments = '--tray'
    $shortcut.WorkingDirectory = $installRoot
    $shortcut.Description = 'DualFlow 双网白名单分流与流量账本'
    $shortcut.Save()
}

# 只清理能够由旧 ownership.json 证明归属的按需计划任务。
$legacyTaskCleanup = 'not-found'
$legacyOwnership = Join-Path $env:LOCALAPPDATA 'DualNetTray\ownership.json'
if (Test-Path -LiteralPath $legacyOwnership) {
    $ownership = Get-Content -LiteralPath $legacyOwnership -Raw | ConvertFrom-Json
    if ([string]$ownership.product -eq 'DualNetTray' -and [string]$ownership.taskName -eq 'DualNetTray') {
        $task = Get-ScheduledTask -TaskName 'DualNetTray' -ErrorAction SilentlyContinue
        if ($null -ne $task) {
            $ownedAction = @($task.Actions | Where-Object {
                ([string]$_.Execute + ' ' + [string]$_.Arguments) -match 'DualNetTray|Start-DualNetTray'
            }).Count -gt 0
            if ($ownedAction) {
                try {
                    Unregister-ScheduledTask -TaskName 'DualNetTray' -Confirm:$false -ErrorAction Stop
                    $legacyTaskCleanup = 'removed'
                }
                catch {
                    $legacyTaskCleanup = 'requires-admin'
                    Write-Warning '旧 DualNetTray 计划任务需要管理员权限清理；该任务为零触发器，不会自动运行。'
                }
            }
            else { $legacyTaskCleanup = 'ownership-mismatch' }
        }
    }
}

[pscustomobject]@{
    Product = 'DualFlow'
    InstalledAt = (Get-Date).ToString('o')
    InstallRoot = $installRoot
    Source = $source
    LegacyTaskCleanup = $legacyTaskCleanup
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $dataRoot 'install.json') -Encoding UTF8

if (-not $SkipLaunch) { Start-Process -FilePath $installedExe -ArgumentList '--tray' }
Write-Host "DualFlow 已安装：$installedExe"
