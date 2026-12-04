@echo off
rem Construye el APK de depuracion. Necesita Node 22+, JDK 21 y el Android SDK (variable ANDROID_HOME).
cd /d "%~dp0"
where node >nul 2>nul || (echo Falta Node.js 22 o superior: https://nodejs.org & exit /b 1)
where java >nul 2>nul || (echo Falta el JDK 21 ^(por ejemplo, Temurin^). & exit /b 1)
if "%ANDROID_HOME%"=="" if "%ANDROID_SDK_ROOT%"=="" (echo Define ANDROID_HOME con la carpeta del Android SDK ^(se instala con Android Studio^). & exit /b 1)
call npm install || exit /b 1
if not exist android call npm run android:agregar || exit /b 1
call npm run sincronizar || exit /b 1
pushd android
call gradlew.bat assembleDebug
set RESULT=%ERRORLEVEL%
popd
if not "%RESULT%"=="0" exit /b %RESULT%
echo.
echo Listo: movil\android\app\build\outputs\apk\debug\app-debug.apk
