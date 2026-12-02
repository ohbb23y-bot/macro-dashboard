# 평일 07:30, 18:30 에 대시보드를 자동 갱신하는 Windows 작업 스케줄러 작업을 만든다.
# 실행: 이 폴더에서 PowerShell 로  .\register_task.ps1   (삭제: Unregister-ScheduledTask -TaskName MacroDashboard)
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = (Get-Command python).Source
$action = New-ScheduledTaskAction -Execute $py -Argument "`"$dir\update.py`"" -WorkingDirectory $dir
$days = 'Monday','Tuesday','Wednesday','Thursday','Friday'
$triggers = @(
  (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At 7:30am),
  (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At 6:30pm)
)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName "MacroDashboard" -Action $action -Trigger $triggers -Settings $settings `
  -Description "매크로 대시보드 데이터 갱신" -Force | Out-Null
Write-Output "등록 완료: 평일 07:30 / 18:30 에 $dir\update.py 실행"
