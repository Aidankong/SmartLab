param(
    [Parameter()]
    [ValidateNotNullOrEmpty()]
    [string]$Url = "http://192.168.10.55:8088/",

    [Parameter()]
    [ValidateNotNullOrEmpty()]
    [string]$Name = "SmartLab Web Console"
)

$ErrorActionPreference = "Stop"

function Get-SafeShortcutName {
    param([string]$Value)

    $invalidChars = [System.IO.Path]::GetInvalidFileNameChars()
    $safeName = $Value
    foreach ($char in $invalidChars) {
        $safeName = $safeName.Replace([string]$char, "_")
    }
    return $safeName.Trim()
}

$shortcutName = Get-SafeShortcutName -Value $Name
if ([string]::IsNullOrWhiteSpace($shortcutName)) {
    throw "Shortcut name cannot be empty."
}

$desktop = [Environment]::GetFolderPath("Desktop")
if ([string]::IsNullOrWhiteSpace($desktop)) {
    throw "Desktop folder was not found."
}

$shortcutPath = Join-Path $desktop "$shortcutName.url"
$shortcutBody = @(
    "[InternetShortcut]"
    "URL=$Url"
)

Set-Content -LiteralPath $shortcutPath -Value $shortcutBody -Encoding UTF8
Write-Host "Created or updated shortcut: $shortcutPath -> $Url"
Write-Host 'Chinese name example: powershell -ExecutionPolicy Bypass -File tools\create_smartlab_web_shortcut.ps1 -Name "SmartLab 控制台"'
