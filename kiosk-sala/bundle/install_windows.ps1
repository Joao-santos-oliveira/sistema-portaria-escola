<#
  Instalador do agente RFID 125 kHz da sala de aula — CES Sarom
  Uso: clique com o botão direito > "Executar com o PowerShell"
  Pede apenas o número da sala (01 a 14) e o X-Device-Token.
#>
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$InstallDir = "C:\CES-Kiosk-Sala"
$DefaultApi = "__DEFAULT_API_URL__"

Write-Host "=== Instalação do leitor RFID da sala — CES Sarom ===" -ForegroundColor Green

do { $num = Read-Host "Número da sala (1 a 14)" } until ($num -match '^\d{1,2}$' -and [int]$num -ge 1 -and [int]$num -le 14)
$SalaId = "sala-{0:D2}" -f [int]$num
$Token = Read-Host "X-Device-Token das salas (fornecido pela coordenação)"
$Api = Read-Host "Endereço do sistema [Enter = $DefaultApi]"
if ([string]::IsNullOrWhiteSpace($Api)) { $Api = $DefaultApi }

$py = (Get-Command pythonw.exe -ErrorAction SilentlyContinue)
if (-not $py) { $py = (Get-Command python.exe -ErrorAction SilentlyContinue) }
if (-not $py) {
    Write-Host "Python 3 não encontrado. Instale em https://www.python.org/downloads/ (marque 'Add to PATH') e rode de novo." -ForegroundColor Red
    exit 1
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item -Force "$Here\kiosk_agent.py" "$InstallDir\kiosk_agent.py"

Write-Host "Testando conexão com $Api ..."
try {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 "$Api/api/v1/health" | Out-Null
    Write-Host "Conexão OK." -ForegroundColor Green
} catch {
    Write-Host "Sem conexão agora — tudo bem: as leituras ficam no buffer offline e sobem quando a rede voltar." -ForegroundColor Yellow
}

$Args = "`"$InstallDir\kiosk_agent.py`" --sala-id $SalaId --api-url $Api --token $Token --buffer-file `"$InstallDir\.offline_buffer_$SalaId.json`" listen-winhook"
$Action = New-ScheduledTaskAction -Execute $py.Source -Argument $Args -WorkingDirectory $InstallDir
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName "CES-Kiosk-RFID" -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Start-ScheduledTask -TaskName "CES-Kiosk-RFID"

Write-Host ""
Write-Host "Instalado: $SalaId -> $Api" -ForegroundColor Green
Write-Host "Painel da sala (link direto): $Api/salas" -ForegroundColor Cyan
Write-Host "TESTE: aproxime um cartão do leitor. A leitura aparece em '$Api/salas' (Frequência nas Salas)."
Write-Host "Log/diagnóstico manual: python `"$InstallDir\kiosk_agent.py`" --sala-id $SalaId --api-url $Api --token <TOKEN> listen-stdin"
