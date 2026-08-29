[CmdletBinding()]
param([switch]$KeepData)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$installRoot = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs\DualFlow')).TrimEnd('\')
$allowedParent = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs')).TrimEnd('\')
if (-not $installRoot.StartsWith($allowedParent + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw '安装目录超出允许范围，卸载中止。'
}
$dataRoot = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'DualFlow')).TrimEnd('\')
if (-not $dataRoot.StartsWith(([IO.Path]::GetFullPath($env:LOCALAPPDATA).TrimEnd('\') + '\'), [StringComparison]::OrdinalIgnoreCase)) {
    throw '数据目录超出允许范围，卸载中止。'
}

Get-Process -Name DualFlow -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Remove-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name DualFlow -ErrorAction SilentlyContinue

$installedExe = Join-Path $installRoot 'DualFlow.exe'
if (Test-Path -LiteralPath $installedExe -PathType Leaf) {
    & $installedExe --unregister-override
    if ($LASTEXITCODE -ne 0) { throw '无法备份并注销 DualFlow 托管覆写，卸载已中止。' }
}

foreach ($shortcut in @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'DualFlow.lnk'),
    (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\DualFlow.lnk')
)) {
    Remove-Item -LiteralPath $shortcut -Force -ErrorAction SilentlyContinue
}

if (Test-Path -LiteralPath $installRoot) {
    $item = Get-Item -LiteralPath $installRoot -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw '安装目录为重解析点，拒绝删除。' }
    Remove-Item -LiteralPath $installRoot -Recurse -Force
}

if (-not $KeepData -and (Test-Path -LiteralPath $dataRoot)) {
    $item = Get-Item -LiteralPath $dataRoot -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw '数据目录为重解析点，拒绝删除。' }
    Remove-Item -LiteralPath $dataRoot -Recurse -Force
}

$message = if ($KeepData) { 'DualFlow 已卸载，流量账本和设置已保留。' } else { 'DualFlow 已卸载。' }
Write-Host $message
