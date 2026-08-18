[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string[]]$InputPath,

    [Parameter(Position = 1)]
    [string]$OutputFile,

    [string]$OutputDir,
    [string]$Browser,
    [string[]]$Css,
    [ValidateSet('A3', 'A4', 'A5', 'Letter', 'Legal', 'Tabloid')]
    [string]$PageSize,
    [string]$Margin,
    [string]$Title,
    [switch]$Recursive,
    [switch]$Toc,
    [switch]$NoToc,
    [switch]$StrictImages,
    [switch]$NoCacheRemoteImages,
    [switch]$KeepHtml,
    [switch]$UnsafeHtml,
    [switch]$Force,
    [switch]$Open,
    [switch]$Json,
    [switch]$FailFast
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $scriptDir 'md_to_pdf.py'
$requirements = Join-Path $scriptDir 'requirements.txt'

if ($OutputFile -and $OutputDir) {
    throw 'OutputFile 与 -OutputDir 不能同时使用。'
}
if ($Toc -and $NoToc) {
    throw '-Toc 与 -NoToc 不能同时使用。'
}

$python = Get-Command python -ErrorAction SilentlyContinue
$pythonPrefix = @()
if (-not $python) {
    $python = Get-Command py -ErrorAction SilentlyContinue
    $pythonPrefix = @('-3')
}
if (-not $python) {
    throw '未找到 Python 3。请先安装 Python 3，并将其加入 PATH。'
}

& $python.Source @pythonPrefix -c "import markdown, yaml, nh3, pymdownx, pygments" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host '首次运行：正在安装转换依赖...' -ForegroundColor Yellow
    & $python.Source @pythonPrefix -m pip install -r $requirements --no-input
    if ($LASTEXITCODE -ne 0) {
        throw '依赖安装失败。请检查网络后重试。'
    }
}

$arguments = @($backend)
$arguments += $InputPath
if ($OutputFile) { $arguments += @('--output', $OutputFile) }
if ($OutputDir) { $arguments += @('--output-dir', $OutputDir) }
if ($Browser) { $arguments += @('--browser', $Browser) }
foreach ($cssFile in $Css) { $arguments += @('--css', $cssFile) }
if ($PageSize) { $arguments += @('--page-size', $PageSize) }
if ($Margin) { $arguments += @('--margin', $Margin) }
if ($Title) { $arguments += @('--title', $Title) }
if ($Recursive) { $arguments += '--recursive' }
if ($Toc) { $arguments += '--toc' }
if ($NoToc) { $arguments += '--no-toc' }
if ($StrictImages) { $arguments += '--strict-images' }
if ($NoCacheRemoteImages) { $arguments += '--no-cache-remote-images' }
if ($KeepHtml) { $arguments += '--keep-html' }
if ($UnsafeHtml) { $arguments += '--unsafe-html' }
if ($Force) { $arguments += '--force' }
if ($Open) { $arguments += '--open' }
if ($Json) { $arguments += '--json' }
if ($FailFast) { $arguments += '--fail-fast' }

& $python.Source @pythonPrefix @arguments
if ($LASTEXITCODE -ne 0) {
    throw "转换失败，退出代码：$LASTEXITCODE"
}
