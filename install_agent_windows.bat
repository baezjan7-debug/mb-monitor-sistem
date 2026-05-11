@echo off
REM ════════════════════════════════════════════════
REM  MB Electronics — Instalador del Agente (Windows)
REM  Ejecutar como Administrador
REM ════════════════════════════════════════════════

echo.
echo  ╔══════════════════════════════════════╗
echo  ║   MB Electronics - Network Agent    ║
echo  ║        Instalador de Servicio        ║
echo  ╚══════════════════════════════════════╝
echo.

REM Verificar que Python esta instalado
python --version >nul 2>&1
IF %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Python no encontrado.
    echo.
    echo Si tienes Windows 7, descarga Python 3.8 ^(ultima version compatible^):
    echo https://www.python.org/ftp/python/3.8.10/python-3.8.10-amd64.exe
    echo.
    echo Si tienes Windows 10 u 11, descarga la version mas reciente:
    echo https://python.org/downloads
    echo.
    echo IMPORTANTE: Durante la instalacion marca "Add Python to PATH"
    pause
    exit /b 1
)

echo [OK] Python encontrado.

REM Instalar pywin32 para servicio de Windows
echo [*] Instalando dependencias...
pip install pywin32 --quiet
IF %ERRORLEVEL% NEQ 0 (
    echo [WARN] No se pudo instalar pywin32. El agente correra en modo tarea programada.
    goto :task_scheduler
)

echo [OK] Dependencias instaladas.
goto :install_service

:install_service
echo [*] Instalando como servicio de Windows...
python mb_agent_service.py install
IF %ERRORLEVEL% NEQ 0 (
    echo [WARN] Error instalando servicio. Usando Tarea Programada.
    goto :task_scheduler
)
python mb_agent_service.py start
echo [OK] Servicio instalado e iniciado.
echo [OK] El agente corre en background automaticamente.
goto :done

:task_scheduler
echo [*] Creando tarea programada (alternativa al servicio)...
schtasks /create /tn "MBElectronicsAgent" /tr "python \"%~dp0mb_agent.py\"" /sc onstart /ru SYSTEM /f >nul 2>&1
IF %ERRORLEVEL% EQU 0 (
    echo [OK] Tarea programada creada. Se iniciara automaticamente al arrancar Windows.
    REM Iniciar ahora en background
    start "" /B pythonw "%~dp0mb_agent.py"
    echo [OK] Agente iniciado en background.
) ELSE (
    echo [ERROR] No se pudo crear la tarea. Asegurate de ejecutar como Administrador.
)

:done
echo.
echo ══════════════════════════════════════════════
echo  Instalacion completada.
echo  Log del agente: %~dp0mb_agent.log
echo  Para desinstalar: ejecuta uninstall_agent.bat
echo ══════════════════════════════════════════════
echo.
pause
