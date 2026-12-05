@echo off
rem Instala CodeForge en esta misma carpeta (portable). No pregunta nada.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\bootstrap.ps1" -Root "%~dp0."
