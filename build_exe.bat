@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title Papyrus - Creation de l'exe

echo ==================================================
echo   Papyrus : creation automatique de l'.exe
echo ==================================================
echo.

REM ---------- 1. Python ----------
echo [1/5] Verification de Python...
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if defined PY goto python_ok

echo Python est introuvable. Installation automatique via winget...
winget install -e --id Python.Python.3.11 --silent --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto nopython
echo.
echo Python vient d'etre installe. FERME cette fenetre puis RELANCE build_exe.bat
pause
exit /b 0

:nopython
echo.
echo [ERREUR] Impossible d'installer Python automatiquement.
echo Installe Python 3.11 depuis https://www.python.org/downloads/ (coche "Add to PATH") puis relance.
pause
exit /b 1

:python_ok
%PY% --version

REM ---------- 2. Environnement virtuel ----------
echo.
echo [2/5] Creation de l'environnement virtuel...
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv
    if errorlevel 1 goto fail
)
call ".venv\Scripts\activate.bat"

REM ---------- 3. Dependances ----------
echo.
echo [3/5] Installation des dependances (quelques minutes)...
python -m pip install --upgrade pip
if errorlevel 1 goto fail
pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail

REM ---------- 4. Construction de l'exe ----------
echo.
echo [4/5] Construction de Papyrus.exe (patience, ca peut prendre 3-10 min)...
pyinstaller --noconfirm --clean --onefile --noconsole --name Papyrus ^
  --collect-all fastembed ^
  --collect-all customtkinter ^
  --collect-all onnxruntime ^
  --collect-all tokenizers ^
  --collect-all huggingface_hub ^
  --copy-metadata fastembed ^
  --copy-metadata tqdm ^
  --copy-metadata requests ^
  --copy-metadata numpy ^
  app_gui.py
if errorlevel 1 goto fail

REM ---------- 5. Finalisation ----------
echo.
echo [5/5] Finalisation...
if not exist "release" mkdir "release"
copy /Y "dist\Papyrus.exe" "release\Papyrus.exe" >nul
if not exist "release\docs" mkdir "release\docs"

REM ---------- Option : Ollama (IA locale gratuite) ----------
where ollama >nul 2>nul
if not errorlevel 1 goto done
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" goto done
echo.
choice /c ON /m "Installer Ollama (IA locale gratuite, ~1 Go) maintenant"
if errorlevel 2 goto done
winget install -e --id Ollama.Ollama --silent --accept-package-agreements --accept-source-agreements
echo Ollama installe. Papyrus telechargera le modele "mistral" tout seul au premier lancement.

:done
echo.
echo ==================================================
echo   TERMINE !
echo   Ton application : %~dp0release\Papyrus.exe
echo   (copie le dossier "release" ou tu veux)
echo ==================================================
start "" "%~dp0release"
pause
exit /b 0

:fail
echo.
echo [ERREUR] Une etape a echoue. Lis le message ci-dessus.
pause
exit /b 1
