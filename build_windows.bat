@echo off
rem ===========================================================================
rem  build_windows.bat - build complet de LASTKEEP, launcher + installateur Windows
rem  A lancer sur une machine Windows 10/11 x64 avec Python 3.11+ (build seulement :
rem  le joueur final n'a besoin de rien) et Inno Setup 6 (https://jrsoftware.org).
rem  Resultat : dist\LASTKEEP\LASTKEEP-Setup-<version>.exe
rem ===========================================================================
setlocal
cd /d "%~dp0"
set "VENV=.venv-build"
set "SELFTEST_LOGS=%CD%\build\selftest-logs"

echo [1/7] Environnement de build isole...
if not exist "%VENV%\Scripts\python.exe" (
  py -3 -m venv "%VENV%" || goto :fail
)
call "%VENV%\Scripts\activate.bat" || goto :fail
python -m pip install --upgrade pip >nul || goto :fail
python -m pip install -r requirements-build.txt || goto :fail

echo [2/7] Icone...
python tools\make_icon.py || goto :fail

echo [3/7] Verification de la syntaxe des sources...
python -m compileall -q . || goto :fail

echo [4/7] Build PyInstaller du jeu (mode fenetre, sans console)...
if exist build\pyi rmdir /s /q build\pyi
pyinstaller --noconfirm --clean --distpath build\pyi --workpath build\work LASTKEEP.spec || goto :fail

echo [5/7] Build PyInstaller du launcher...
pyinstaller --noconfirm --clean --distpath build\pyi\LASTKEEP --workpath build\work-launcher ^
  LASTKEEP-Launcher.spec || goto :fail

echo [6/7] Auto-test du build gele (ressources, audio, sauvegarde, 10 cartes)...
if exist "%SELFTEST_LOGS%" rmdir /s /q "%SELFTEST_LOGS%"
set "LASTKEEP_LOG_DIR=%SELFTEST_LOGS%"
start /wait "" "build\pyi\LASTKEEP\LASTKEEP.exe" --selftest
set "RC=%ERRORLEVEL%"
set "LASTKEEP_LOG_DIR="
type "%SELFTEST_LOGS%\lastkeep.log"
if not "%RC%"=="0" (
  echo.
  echo *** AUTO-TEST EN ECHEC - voir le journal ci-dessus ***
  goto :fail
)

echo [7/7] Installateur Inno Setup...
set "ISCC="
for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do (
  if exist %%P set "ISCC=%%~P"
)
if not defined ISCC (
  echo Inno Setup 6 introuvable : installez-le depuis https://jrsoftware.org/isdl.php
  goto :fail
)
for /f %%V in ('python -c "import config;print(config.GAME_VERSION)"') do set "VER=%%V"
"%ISCC%" /DMyAppVersion=%VER% installer\LASTKEEP.iss || goto :fail

copy /y docs\LISEZMOI.txt dist\LASTKEEP\ >nul
echo.
echo ===========================================================================
echo  TERMINE : dist\LASTKEEP\LASTKEEP-Setup-%VER%.exe
echo ===========================================================================
exit /b 0

:fail
echo.
echo *** BUILD EN ECHEC ***
exit /b 1
