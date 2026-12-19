$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$distPath = Join-Path $projectRoot "dist"
$buildPath = Join-Path $projectRoot "build"
$venvPath = Join-Path $projectRoot ".build-venv"
$artifactPath = Join-Path $projectRoot "artifacts"
$installerSource = Join-Path $projectRoot "installer\Setup.cs"
$payloadZip = Join-Path $artifactPath "AliceControlPayload.zip"
$setupPath = Join-Path $artifactPath "AliceControlSetup.exe"
$specPath = Join-Path $projectRoot "AliceControl.spec"
$previousPipCacheDir = $env:PIP_CACHE_DIR

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Для пересборки GLB-моделей нужен Node.js 20+. Готовые модели уже включены в проект."
}
$nodeVersionText = node --version
if ($nodeVersionText -notmatch '^v(\d+)\.' -or [int]$Matches[1] -lt 20) {
    throw "Для пересборки GLB-моделей нужен Node.js 20 или новее."
}
$existingBuildPython = Join-Path $venvPath "Scripts\python.exe"
if (Test-Path -LiteralPath $existingBuildPython) {
    $pythonLauncher = $existingBuildPython
    $pythonArgs = @()
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $pythonLauncher = (Get-Command python).Source
    $pythonArgs = @()
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonLauncher = (Get-Command py).Source
    $pythonArgs = @("-3")
} else {
    throw "Для сборки нужен Python 3.11+. На компьютере пользователя установленного приложения Python не требуется."
}
$pythonVersionText = & $pythonLauncher @pythonArgs --version
if ($LASTEXITCODE -ne 0 -or $pythonVersionText -notmatch 'Python (\d+)\.(\d+)') {
    throw "Не удалось запустить установленный Python."
}
if ([int]$Matches[1] -lt 3 -or ([int]$Matches[1] -eq 3 -and [int]$Matches[2] -lt 11)) {
    throw "Для сборки нужен Python 3.11 или новее."
}

Push-Location $projectRoot
try {
    # Release builds use the validated GLB assets already shipped in models\glb.
    # Do not regenerate this directory here: that would overwrite imported user-provided models.
    if (-not (Test-Path -LiteralPath (Join-Path $venvPath "Scripts\python.exe"))) {
        & $pythonLauncher @pythonArgs -m venv $venvPath
        if ($LASTEXITCODE -ne 0) { throw "Не удалось создать виртуальную среду сборки на диске проекта." }
    }
    $buildPython = Join-Path $venvPath "Scripts\python.exe"
    New-Item -ItemType Directory -Force -Path $buildPath | Out-Null
    $env:PIP_CACHE_DIR = Join-Path $buildPath "pip-cache"
    & $buildPython -m pip install --disable-pip-version-check pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "Не удалось установить инструменты сборки Python." }
    & $buildPython -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Не удалось установить зависимости сборки." }
    & $buildPython -m PyInstaller --noconfirm --clean --distpath $distPath --workpath $buildPath $specPath
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller завершился с ошибкой." }

    New-Item -ItemType Directory -Force -Path $artifactPath | Out-Null
    if (-not (Test-Path -LiteralPath $installerSource)) { throw "Не найден фирменный установщик: $installerSource" }
    $compilerCandidates = @(
        (Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
        (Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe")
    )
    $csharpCompiler = $compilerCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $csharpCompiler) { throw "Для фирменного установщика требуется .NET Framework 4.5 или новее." }

    $uninstallerSource = Join-Path $projectRoot "installer\Uninstaller.cs"
    $uninstallerPath = Join-Path $distPath "AliceControl\Uninstall Alice Control.exe"
    if (-not (Test-Path -LiteralPath $uninstallerSource)) { throw "Не найден модуль удаления: $uninstallerSource" }
    $uninstallerArgs = @(
        "/nologo", "/target:winexe", "/platform:anycpu", "/optimize+",
        "/out:$uninstallerPath", "/win32icon:$(Join-Path $projectRoot 'assets\alice-control.ico')",
        "/reference:System.dll", "/reference:System.Core.dll", "/reference:System.Drawing.dll",
        "/reference:System.Windows.Forms.dll", $uninstallerSource
    )
    & $csharpCompiler @uninstallerArgs
    if ($LASTEXITCODE -ne 0) { throw "Не удалось собрать модуль удаления Alice Control." }

    if (Test-Path -LiteralPath $payloadZip) { Remove-Item -LiteralPath $payloadZip -Force }
    Compress-Archive -Path (Join-Path $distPath "AliceControl\*") -DestinationPath $payloadZip -CompressionLevel Optimal
    if (-not (Test-Path -LiteralPath $payloadZip)) { throw "Не удалось подготовить файлы установщика." }
    $compilerArgs = @(
        "/nologo", "/target:winexe", "/platform:anycpu", "/optimize+",
        "/out:$setupPath", "/win32icon:$(Join-Path $projectRoot 'assets\alice-control.ico')",
        "/resource:$payloadZip,AliceControlSetup.Payload.zip",
        "/reference:System.dll", "/reference:System.Core.dll", "/reference:System.Drawing.dll",
        "/reference:System.Windows.Forms.dll", "/reference:System.IO.Compression.dll",
        "/reference:System.IO.Compression.FileSystem.dll", $installerSource
    )
    & $csharpCompiler @compilerArgs
    if ($LASTEXITCODE -ne 0) { throw "Не удалось собрать фирменный установщик Alice Control." }
    $hash = (Get-FileHash -LiteralPath $setupPath -Algorithm SHA256).Hash.ToLowerInvariant()
    Set-Content -LiteralPath (Join-Path $artifactPath "AliceControlSetup.exe.sha256") -Value $hash -Encoding ASCII
    Write-Host "Установщик готов: $setupPath"
    Write-Host "SHA-256: $hash"
} finally {
    if ($null -eq $previousPipCacheDir) {
        Remove-Item Env:PIP_CACHE_DIR -ErrorAction SilentlyContinue
    } else {
        $env:PIP_CACHE_DIR = $previousPipCacheDir
    }
    Pop-Location
}
