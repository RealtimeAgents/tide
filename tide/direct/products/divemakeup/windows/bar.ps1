# bar.ps1 ready | enter: wait for Dive Makeup's floating bar, or put the sentence into its text field. It
# goes through UI Automation: no mouse, no keyboard, no clipboard. The field opens with the quick settings,
# since the bar's own prompt would start to listen as well.
param([string]$what)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$ui = [Windows.Automation.AutomationElement]

# The element of its windows whose $property is $value. The bar is one window; with its field open, another
# takes its place.
function Find($property, $value) {
  $wanted = New-Object Windows.Automation.PropertyCondition $property, $value
  foreach ($process in Get-Process dive -ErrorAction SilentlyContinue) {
    $its = New-Object Windows.Automation.PropertyCondition $ui::ProcessIdProperty, $process.Id
    foreach ($window in $ui::RootElement.FindAll('Children', $its)) {
      if ($found = $window.FindFirst('Descendants', $wanted)) { return $found }
    }
  }
}
function Button($name) { Find $ui::NameProperty $name }
function Field { Find $ui::ControlTypeProperty ([Windows.Automation.ControlType]::Edit) }

# What $look finds within $seconds. It fails while a window is changing.
function Await($seconds, $lacks, [scriptblock]$look) {
  $end = (Get-Date).AddSeconds($seconds)
  while ((Get-Date) -lt $end) {
    try { if ($found = & $look) { return $found } } catch { }
    Start-Sleep -Milliseconds 100
  }
  throw $lacks
}
function Press($name) {
  $button = Await 30 "Dive Makeup shows no button $name" { Button $name }
  $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
}

# The bar names its mode, which is Read-Only until it may act.
$mode = { Button 'Full Auto' }
if ($what -eq 'ready') {
  $null = Await 60 'Dive Makeup is not in Full Auto' $mode
  exit
}
# The field is open already when the last task ended with a question.
if (-not (Field)) {
  $null = Await 10 'Dive Makeup left Full Auto' $mode
  Press 'Quick Settings'
}
$words = $env:TIDE_INSTRUCTION
$null = Await 10 'It shows no text field' {
  $value = (Field).GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
  $value.SetValue($words)
  $value.Current.Value -eq $words
}
Press 'Send'
