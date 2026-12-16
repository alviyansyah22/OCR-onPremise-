@echo off
netsh advfirewall firewall delete rule name="OCR_Cluster_Master" >nul 2>&1
netsh advfirewall firewall add rule name="OCR_Cluster_Master" dir=in action=allow protocol=TCP localport=5432,8000,8001 profile=any
