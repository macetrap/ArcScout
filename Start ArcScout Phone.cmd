@echo off
setlocal
title ArcScout - Phone and PC
echo Use only on a trusted home network. Videos travel over local HTTP.
echo Keep this PC awake and scan the QR code with your phone.
echo Press Ctrl+C here to stop. Sharing expires after two hours.
call "%~dp0Start ArcScout.cmd" phone
