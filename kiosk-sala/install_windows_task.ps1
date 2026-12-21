param(
    [string]$SalaId = "sala-01",
    [string]$ApiUrl = "https://portaria.cooperativaeducacionalsarom.com",
    [string]$DeviceToken = "ces-device-token-salas-usb-01",
    [string]$InstallDir = "C:\CES-Kiosk-Sala"
)

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item -Force ".\kiosk_agent.py" "$InstallDir\kiosk_agent.py"
Copy-Item -Force ".\requirements.txt" "$InstallDir\requirements.txt"

pip install -r "$InstallDir\requirements.txt"

$Action = New-ScheduledTaskAction -Execute "python.exe" `
    -Argument "`"$InstallDir\kiosk_agent.py`" --sala-id $SalaId --api-url $ApiUrl --token $DeviceToken listen-stdin" `
    -WorkingDirectory $InstallDir
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName "CES-Kiosk-RFID-$SalaId" -Action $Action -Trigger $Trigger -Settings $Settings -Force
Write-Host "Tarefa agendada CES-Kiosk-RFID-$SalaId instalada com sucesso em $InstallDir"
