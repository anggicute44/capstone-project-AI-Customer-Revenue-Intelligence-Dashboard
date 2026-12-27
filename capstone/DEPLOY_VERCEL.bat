@echo off
REM Deploy versi online (baca saja) ke Vercel.
REM Yang ikut di-deploy: hasil proses terakhir perusahaan AKTIF di menu Admin (data, model, hasil inferensi).
REM Upload / inferensi / retrain dilakukan di aplikasi lokal dulu, lalu jalankan file ini lagi.
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Python aplikasi belum siap. Jalankan START_VTEKI.bat sekali dulu, lalu coba lagi.
  pause
  exit /b 1
)
where npx >nul 2>nul
if errorlevel 1 (
  echo Node.js belum terpasang. Install dari https://nodejs.org lalu jalankan lagi.
  pause
  exit /b 1
)
echo [1/3] Menyiapkan paket deploy dari perusahaan aktif...
"%PY%" "%~dp0scripts\siapkan_vercel.py"
if errorlevel 1 (
  pause
  exit /b 1
)
cd /d "%~dp0_vercel_deploy"
echo [2/3] Memeriksa login Vercel...
call npx --yes vercel@latest whoami >nul 2>nul
if errorlevel 1 (
  echo Belum login ke Vercel. Ikuti petunjuk login yang muncul di bawah / di browser.
  call npx --yes vercel@latest login
  if errorlevel 1 (
    echo Login Vercel gagal. Coba jalankan lagi file ini.
    pause
    exit /b 1
  )
)
echo [3/3] Deploy ke Vercel (beberapa menit)...
call npx --yes vercel@latest deploy --prod --yes
echo.
echo Link publik ada di baris "Production:" / "Aliased:" di atas.
pause
