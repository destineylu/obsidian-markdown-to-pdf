[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$InputFile,

    [Parameter(Position = 1)]
    [string]$OutputFile,

    [string]$Browser,

    [switch]$Force,

    [switch]$Open
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $scriptDir 'md_to_pdf.py'

$inputPath = (Resolve-Path -LiteralPath $InputFile).Path
if ([IO.Path]::GetExtension($inputPath) -notin @('.md', '.markdown')) {
    throw "输入文件必须是 .md 或 .markdown：$inputPath"
}

if ([string]::IsNullOrWhiteSpace($OutputFile)) {
    $outputPath = [IO.Path]::ChangeExtension($inputPath, '.pdf')
} else {
    $outputPath = [IO.Path]::GetFullPath($OutputFile)
}

if ((Test-Path -LiteralPath $outputPath) -and -not $Force) {
    throw "目标 PDF 已存在：$outputPath。确认覆盖时请加 -Force。"
}

$python = Get-Command python -ErrorAction SilentlyContinue
$pythonArgs = @()
if (-not $python) {
    $python = Get-Command py -ErrorAction SilentlyContinue
    $pythonArgs = @('-3')
}
if (-not $python) {
    throw '未找到 Python 3。请先安装 Python 3，并勾选 Add Python to PATH。'
}

& $python.Source @pythonArgs -c "import markdown" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host '首次运行：正在安装 Python-Markdown...' -ForegroundColor Yellow
    & $python.Source @pythonArgs -m pip install markdown --no-input
    if ($LASTEXITCODE -ne 0) {
        throw 'Python-Markdown 安装失败。请检查网络后重试。'
    }
}

$arguments = @($backend, $inputPath, $outputPath)
if ($Browser) {
    $arguments += @('--browser', $Browser)
}

& $python.Source @pythonArgs @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Markdown 转 PDF 失败，退出码：$LASTEXITCODE"
}

Write-Host "PDF 已生成：$outputPath" -ForegroundColor Green
if ($Open) {
    Start-Process -FilePath $outputPath
}
