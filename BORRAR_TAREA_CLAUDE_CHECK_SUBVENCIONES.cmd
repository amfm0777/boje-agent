@echo off
chcp 65001 >nul
rem Abre la tarea programada de Claude "Revision mensual de ayudas" para borrarla.
rem Claude no ofrece ninguna API para borrar tareas: se borra desde la web con tu sesion.
set "URL=https://claude.ai/code/routines/trig_01H2zg4dfpScsCuSunJCBBu7"

echo.
echo  Borrar la tarea mensual de ayudas (BOE·BOJA Claro)
echo  ==================================================
echo.
echo  Se va a abrir en el navegador:
echo    %URL%
echo.
echo  Pasos:
echo    1. Inicia sesion en claude.ai si te lo pide.
echo    2. En la pagina de la tarea, abre el menu (...) o "Settings".
echo    3. Pulsa "Delete" (Eliminar) y confirma.
echo    4. Si solo quieres pausarla, desactiva el interruptor "Enabled".
echo.
echo  Si el enlace no funciona, entra en https://claude.ai/code/routines
echo  y busca "Revision mensual de ayudas — BOE·BOJA Claro".
echo.
start "" "%URL%"
pause
