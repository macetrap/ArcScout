@echo off
setlocal
rem Rebuild from an x64 VS 2022 developer prompt with the C++ build tools.
pushd "%~dp0"
if not exist build mkdir build
cl.exe /nologo /O2 /MT /W4 /fp:precise /guard:cf /LD /Fobuild\flight_match.obj flight_match.c /link /out:flight_match.dll /implib:build\flight_match.lib /DYNAMICBASE /NXCOMPAT
set code=%errorlevel%
popd
exit /b %code%
