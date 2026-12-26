param(
  [Parameter(Mandatory=$true)][string]$BinPath,
  [string]$OutTxt = ".\bootlog_decoded.txt"
)
$ErrorActionPreference = 'Stop'
$data = [System.IO.File]::ReadAllBytes((Resolve-Path $BinPath))
function U32($buf, $off) { [BitConverter]::ToUInt32($buf, $off) }
function U64($buf, $off) { [BitConverter]::ToUInt64($buf, $off) }
function Str($buf, $off, $len) { [System.Text.Encoding]::ASCII.GetString($buf, $off, $len).TrimEnd("`0") }
$states = @{ 0='Blank'; 1='BootStarted'; 2='RoundCommitted'; 3='WriteError'; 4='PanicEntering'; 5='PanicFlushed'; 6='PanicTextFlushed' }

$hMagic = Str $data 0 8
$msgFirst = U32 $data 36
$msgBlocks = U32 $data 40
$msgBytes = U32 $data 44
$state = U32 $data 84
$msgMode = U32 $data 148
$msgHead = ([uint64](U32 $data 160) -shl 32) -bor (U32 $data 156)

Write-Output "=== BLOCK 0 HEADER (SHLOG001) ==="
Write-Output ("magic='$hMagic' ver=$(U32 $data 8) first_lba=$(U64 $data 24) uptime_s=$(U32 $data 64) rounds=$(U32 $data 68) errs=$(U32 $data 72) state=$state ($($states[[int]$state]))")
Write-Output ("msg_mode=$msgMode msg_head=$msgHead msg_bytes=$msgBytes boot_index=$(U32 $data 204) panic_attempts=$(U32 $data 224)")

$sbOff = 273 * 4096
Write-Output "=== BLOCK 273 STATE BLOCK (SHLOGST1) ==="
Write-Output ("magic='$(Str $data $sbOff 8)' ver=$(U32 $data ($sbOff+8)) boot_idx=$(U32 $data ($sbOff+12)) state=$(U32 $data ($sbOff+16)) ($($states[[int](U32 $data ($sbOff+16))])) uptime_ms=$(U64 $data ($sbOff+32))")

if ($hMagic -eq 'SHLOG001' -and $msgBlocks -gt 0) {
  $msgOff = $msgFirst * 4096
  $cap = $msgBlocks * 4096
  if ($msgMode -eq 1 -and $msgHead -gt 0) {
    $len = [int][Math]::Min([uint64]$cap, $msgHead)
    $end = [int]($msgHead % [uint64]$cap)
    $start = ($end - $len + $cap) % $cap
    $buf = New-Object byte[] $len
    for ($i = 0; $i -lt $len; $i++) { $buf[$i] = $data[$msgOff + (($start + $i) % $cap)] }
    $text = [System.Text.Encoding]::ASCII.GetString($buf)
  } else {
    $len = [int][Math]::Min([uint64]$cap, [uint64]$msgBytes)
    $text = [System.Text.Encoding]::ASCII.GetString($data, $msgOff, $len).TrimEnd("`0")
  }
  [System.IO.File]::WriteAllText($OutTxt, $text, [System.Text.Encoding]::UTF8)
  Write-Output "Decoded $($text.Length) bytes -> $OutTxt"
  ($text -split "`r?`n") | Select-Object -Last 60
} else {
  Write-Output "No valid SHLOG001 header found."
}
