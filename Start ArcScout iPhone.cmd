@echo off
setlocal
title ArcScout - iPhone session
echo Use only on a trusted home network. Video travels over local HTTP.
echo To stop sharing, press Ctrl+C here. The session expires in two hours.
call "%~dp0Start ArcScout.cmd" phone
