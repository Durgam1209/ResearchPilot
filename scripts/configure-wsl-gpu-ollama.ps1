<#
.SYNOPSIS
    Configures Windows host Ollama GPU offload access for WSL2 ResearchPilot.
.DESCRIPTION
    Creates an optional inbound Windows Firewall rule allowing WSL2 (vEthernet (WSL))
    to reach Windows host Ollama on TCP port 11434, and prints the exact
    RESEARCHPILOT_OLLAMA_URL and .wslconfig guidance.
    Run from an elevated Windows PowerShell terminal if you want WSL2 workflows
    to offload inference to your Windows NVIDIA/AMD GPU instead of WSL CPU.
#>
param(
    [int]$Port = 11434,
    [string]$MemoryLimit = "10GB"
)

$ErrorActionPreference = "Stop"

Write-Host "== ResearchPilot Optional Windows GPU Offload Setup ==" -ForegroundColor Cyan

# 1. Allow TCP Port 11434 across WSL vEthernet / Private profile
$RuleName = "ResearchPilot-Ollama-WSL2-$Port"
$existing = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
if (-not $existing) {
    New-NetFirewallRule `
        -DisplayName $RuleName `
        -Direction Inbound `
        -Action Allow `
        -Protocol TCP `
        -LocalPort $Port `
        -InterfaceAlias "vEthernet (WSL*)" | Out-Null
    Write-Host "[OK] Created firewall rule '$RuleName' for vEthernet (WSL*) TCP $Port." -ForegroundColor Green
} else {
    Write-Host "[OK] Firewall rule '$RuleName' already exists." -ForegroundColor Green
}

# 2. Ensure Ollama listens on all local interfaces (0.0.0.0:11434) for host->WSL bridge
$currentHostEnv = [Environment]::GetEnvironmentVariable("OLLAMA_HOST", "User")
if ($currentHostEnv -ne "0.0.0.0:$Port") {
    [Environment]::SetEnvironmentVariable("OLLAMA_HOST", "0.0.0.0:$Port", "User")
    Write-Host "[OK] Set user environment OLLAMA_HOST=0.0.0.0:$Port (restart Ollama tray app to apply)." -ForegroundColor Yellow
} else {
    Write-Host "[OK] OLLAMA_HOST already set to 0.0.0.0:$Port." -ForegroundColor Green
}

# 3. Print .wslconfig recommendation and WSL2 RESEARCHPILOT_OLLAMA_URL
$wslConfigPath = Join-Path $env:USERPROFILE ".wslconfig"
Write-Host ""
Write-Host "Recommended $wslConfigPath snippet:" -ForegroundColor Cyan
Write-Host "[wsl2]"
Write-Host "memory=$MemoryLimit"
Write-Host "swap=4GB"
Write-Host ""
Write-Host "Inside WSL2, point ResearchPilot backend/.env at Windows host gateway IP:" -ForegroundColor Cyan
Write-Host "  HOST_IP=`$(ip route | awk '/^default/ {print `$3}')"
Write-Host "  RESEARCHPILOT_OLLAMA_URL=http://`$HOST_IP:$Port"
