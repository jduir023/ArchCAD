' DennCad — launch pythonw.exe (no console). Not a frozen .exe.
Option Explicit
Dim sh, fso, root, pythonw, mainpy, stage, cmd, i
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = root & "\python\pythonw.exe"
' Build tree: packaging\Launch.vbs → packaging\stage\python\pythonw.exe
If Not fso.FileExists(pythonw) Then
  stage = root & "\stage"
  If fso.FileExists(stage & "\python\pythonw.exe") Then
    root = stage
    pythonw = root & "\python\pythonw.exe"
  End If
End If
mainpy = root & "\main.py"
If Not fso.FileExists(pythonw) Then
  MsgBox "pythonw.exe is missing from:" & vbCrLf & pythonw & vbCrLf & vbCrLf _
    & "Install DennCad from the .msi, or run Launch.vbs in the stage folder.", _
    16, "DennCad"
  WScript.Quit 1
End If
If Not fso.FileExists(mainpy) Then
  MsgBox "main.py is missing from:" & vbCrLf & mainpy, 16, "DennCad"
  WScript.Quit 1
End If
sh.CurrentDirectory = root
sh.Environment("Process")("PYTHONPATH") = root
sh.Environment("Process")("PYTHONIOENCODING") = "utf-8"
sh.Environment("Process")("PYTHONUTF8") = "1"
sh.Environment("Process")("PYTHONDONTWRITEBYTECODE") = "1"
cmd = """" & pythonw & """ """ & mainpy & """"
For i = 0 To WScript.Arguments.Count - 1
  cmd = cmd & " """ & Replace(WScript.Arguments(i), """", "") & """"
Next
sh.Run cmd, 1, False
