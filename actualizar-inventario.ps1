# =============================================================
# actualizar-inventario.ps1  —  Milena's Shoes
# =============================================================
# Uso: clic derecho → Ejecutar con PowerShell
#      (o desde terminal: .\actualizar-inventario.ps1)
#
# Qué hace:
#   1. Lee el Excel "LISTA ZAPATILLAS.xlsx"
#   2. Filtra solo los que tienen DISPONIBLE = S
#   3. Genera catalogo.json (lo lee la pagina web)
#   4. Hace git add + commit + push → GitHub Pages actualizado
# =============================================================

Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force

$base   = Split-Path -Parent $MyInvocation.MyCommand.Path
$xlPath = Join-Path $base "assets\LISTA ZAPATILLAS.xlsx"
$jsonPath = Join-Path $base "catalogo.json"

if (-not (Test-Path $xlPath)) {
  Write-Host "ERROR: No se encontro el Excel en $xlPath" -ForegroundColor Red
  Read-Host "Presiona Enter para cerrar"
  exit 1
}

Write-Host ""
Write-Host "Milena's Shoes — Actualizador de inventario" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "Leyendo: $xlPath"

# Abrir Excel
$xl = New-Object -ComObject Excel.Application
$xl.Visible = $false
$xl.DisplayAlerts = $false
$wb = $xl.Workbooks.Open($xlPath, 0, $true)

# Encontrar la hoja (acepta cualquier nombre)
$ws = $null
for ($i = 1; $i -le $wb.Sheets.Count; $i++) {
  $sh = $wb.Sheets.Item($i)
  if ($sh.Type -eq 1 -or $sh.Type -eq -4167) { $ws = $sh; break }
}
if ($null -eq $ws) {
  Write-Host "ERROR: No se encontro hoja de datos en el Excel." -ForegroundColor Red
  $wb.Close($false); $xl.Quit(); exit 1
}
Write-Host "Hoja encontrada: $($ws.Name)"

# Encontrar fila de encabezados (buscar NUMERO en cols 1-5, filas 1-5)
$headerRow = $null
$colNum = $null; $colGen = $null; $colMarca = $null
$colRef = $null; $colTalla = $null; $colVenta = $null; $colDisp = $null; $colCat = $null

for ($r = 1; $r -le 5; $r++) {
  for ($c = 1; $c -le 12; $c++) {
    $v = "$($ws.Cells.Item($r,$c).Value2)".Trim().ToUpper()
    if ($v -eq "NUMERO") { $headerRow = $r; $colNum = $c }
    if ($v -eq "GENERO")     { $colGen   = $c }
    if ($v -eq "MARCA")      { $colMarca = $c }
    if ($v -eq "REFERENCIA") { $colRef   = $c }
    if ($v -eq "TALLA")      { $colTalla = $c }
    if ($v -in @("VENTA","PRECIO")) { $colVenta = $c }
    if ($v -eq "DISPONIBLE") { $colDisp  = $c }
    if ($v -eq "CATEGORIA")  { $colCat   = $c }
  }
  if ($null -ne $headerRow) { break }
}

if ($null -eq $headerRow) {
  Write-Host "ERROR: No se encontro la fila de encabezados." -ForegroundColor Red
  $wb.Close($false); $xl.Quit(); exit 1
}

Write-Host "Encabezados en fila $headerRow — Columnas: NUM=$colNum GEN=$colGen MARCA=$colMarca REF=$colRef TALLA=$colTalla VENTA=$colVenta DISP=$colDisp"

# Encontrar ultima fila
$lastRow = $ws.Cells.SpecialCells(11).Row

# ── Limpieza de datos ──
# Corrige errores de digitacion del Excel para que el filtro de marcas de la web
# no muestre duplicados ("SKRCHERS" y "SKECHERS"). Agregar aqui los nuevos que aparezcan.
$erratas = [ordered]@{
  'NE BALANCE'   = 'NEW BALANCE'
  'OF WHITE'     = 'OFF WHITE'
  'LOIS VUITTON' = 'LOUIS VUITTON'
  'SKRCHERS'     = 'SKECHERS'
  'OC ON CLOUD'  = 'ON CLOUD'
}
# Marcas que en realidad son modelos de otra marca
$modeloComoMarca = @{ 'SAMBA' = 'ADIDAS'; 'SUPERSTAR' = 'ADIDAS'; 'UNDER' = 'UNDER ARMOUR'; 'JORDAN' = 'NIKE' }

function Normalize-Texto([string]$s) {
  $s = ($s -replace '\s+', ' ').Trim().ToUpper()
  foreach ($k in $erratas.Keys) { $s = $s -replace "\b$([regex]::Escape($k))\b", $erratas[$k] }
  return $s
}

# "36 AL 39", "EU 36 AL  39" -> "EU 36 AL 39"
function Normalize-Talla([string]$s) {
  $s = ($s -replace '\s+', ' ').Trim().ToUpper()
  if ($s -match '^(EU )?(\d+) AL (\d+)$') { return "EU $($Matches[2]) AL $($Matches[3])" }
  return $s
}

# Leer productos
$products = @()
$skipped  = 0
for ($r = ($headerRow + 1); $r -le $lastRow; $r++) {
  $num = $ws.Cells.Item($r, $colNum).Value2
  if ($num -eq $null -or "$num".Trim() -eq "") { continue }

  # Filtrar por DISPONIBLE
  if ($null -ne $colDisp) {
    $disp = "$($ws.Cells.Item($r, $colDisp).Value2)".Trim().ToUpper()
    if ($disp -eq "N") { $skipped++; continue }
  }

  $g = "$($ws.Cells.Item($r,$colGen).Value2)".Trim()
  $gNorm = switch ($g.ToUpper()) {
    "H"     { "H" }
    "M"     { "M" }
    "M Y H" { "U" }
    default { "U" }
  }

  $p = 0
  if ($null -ne $colVenta) {
    $pv = $ws.Cells.Item($r, $colVenta).Value2
    if ($null -ne $pv) { $p = [int]$pv }
  }

  $marca = Normalize-Texto "$($ws.Cells.Item($r,$colMarca).Value2)"
  $ref   = Normalize-Texto "$($ws.Cells.Item($r,$colRef).Value2)"
  # Modelos que en el Excel quedaron escritos en la columna MARCA
  if ($modeloComoMarca.ContainsKey($marca)) {
    if ($ref -notmatch "^$([regex]::Escape($marca))\b") { $ref = "$marca $ref".Trim() }
    $marca = $modeloComoMarca[$marca]
  }

  $prod = [ordered]@{
    id = [int]$num
    g  = $gNorm
    m  = $marca
    r  = $ref
    t  = Normalize-Talla "$($ws.Cells.Item($r,$colTalla).Value2)"
    p  = $p
  }
  # Conjuntos deportivos: columna CATEGORIA = CONJUNTO (la agrega importar-lote.py)
  $cat = if ($null -ne $colCat) { "$($ws.Cells.Item($r,$colCat).Value2)".Trim().ToUpper() } else { "" }
  if ($cat.StartsWith("CONJ") -or $ref.StartsWith("CONJUNTO")) { $prod.c = "C" }
  $products += $prod
}

$wb.Close($false)
$xl.Quit()
[System.Runtime.Interopservices.Marshal]::ReleaseComObject($xl) | Out-Null

Write-Host "Productos disponibles (S): $($products.Count)"
if ($skipped -gt 0) { Write-Host "Productos ocultos (N): $skipped" -ForegroundColor Yellow }

# Generar JSON
$jsonArr = $products | ForEach-Object { [PSCustomObject]$_ }
$json = $jsonArr | ConvertTo-Json -Compress
[System.IO.File]::WriteAllText($jsonPath, $json, [System.Text.Encoding]::UTF8)
Write-Host "catalogo.json actualizado: $($products.Count) productos" -ForegroundColor Green

# Miniaturas livianas para el catalogo y el carrusel (assets/car-thumb)
Write-Host ""
Write-Host "Generando miniaturas..." -ForegroundColor Cyan
python (Join-Path $base "generar-miniaturas.py")
if ($LASTEXITCODE -ne 0) {
  Write-Host "Aviso: algunas miniaturas no se generaron (la web usara la foto grande)." -ForegroundColor Yellow
  Write-Host "Si dice 'No module named PIL': python -m pip install --user pillow" -ForegroundColor Yellow
}

# Git push (incluye catalogo.json y cualquier foto nueva).
# El Excel NO se sube: tiene la columna COSTO y GitHub Pages lo dejaria descargable al publico.
Write-Host ""
Write-Host "Subiendo a GitHub..." -ForegroundColor Cyan
Set-Location $base
git add catalogo.json
git add "assets/*.jpeg"
git add "assets/*.jpg"
git add "assets/*.png"
git add "assets/*.webp"
git add "assets-thumb/*.jpeg"
git add "assets-thumb/*.jpg"
git add "assets/car-thumb/*.webp"
$status = git status --porcelain
if ($status) {
  git commit -m "inventario: $($products.Count) productos disponibles ($(Get-Date -Format 'yyyy-MM-dd'))"
  git push origin main
} else {
  Write-Host "Sin cambios nuevos que subir." -ForegroundColor Yellow
}

if ($LASTEXITCODE -eq 0) {
  Write-Host ""
  Write-Host "Listo! Los cambios se veran en milenashoes.online en ~2 minutos." -ForegroundColor Green
} else {
  Write-Host "Push fallido. Revisa la conexion o ejecuta 'git push' manualmente." -ForegroundColor Red
}

Write-Host ""
Read-Host "Presiona Enter para cerrar"
