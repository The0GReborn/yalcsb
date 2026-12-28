' Builds the standalone YALCSB folder (src\dist).
' Put this file next to pyproject.toml and double-click it.
Option Explicit

Dim shell, fso, root, src, dist, python

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

root = fso.GetParentFolderName(WScript.ScriptFullName)
src = fso.BuildPath(root, "src")
dist = fso.BuildPath(src, "dist")
python = fso.BuildPath(root, ".venv\Scripts\python.exe")

If Not fso.FileExists(fso.BuildPath(src, "build.py")) Then
    Fail "src\build.py not found. Put this script next to pyproject.toml."
End If

' A running copy locks files in dist
If IsRunning() Then Fail "YALCSB is running. Quit it from the tray, then run this again."

shell.CurrentDirectory = root

If Not fso.FileExists(python) Then
    Run "py -3.14 -m venv .venv", "Creating the virtual environment (is Python 3.14 installed?)"
End If

Run Q(python) & " -m pip install -e " & Q(".[packaging]"), "Installing dependencies (Git must be installed)"

If fso.FolderExists(dist) Then
    On Error Resume Next
    fso.DeleteFolder dist, True
    If Err.Number <> 0 Then Fail "Could not delete the old src\dist. Close anything using it and try again."
    On Error GoTo 0
End If

shell.CurrentDirectory = src
Run Q(python) & " build.py build_exe", "The build"

If Not fso.FileExists(fso.BuildPath(dist, "yalcsb.exe")) Then Fail "Build finished but yalcsb.exe is missing."

MsgBox "Done: " & dist, vbInformation, "YALCSB build"

Function Q(text)
    Q = Chr(34) & text & Chr(34)
End Function

' Runs a command in a console window, which stays open if the command fails
Sub Run(command, what)
    If shell.Run("cmd /c " & Q(command & " || (pause & exit 1)"), 1, True) <> 0 Then Fail what & " failed."
End Sub

Function IsRunning()
    Dim wmi, found
    Set wmi = GetObject("winmgmts:\\.\root\cimv2")
    Set found = wmi.ExecQuery("SELECT Name FROM Win32_Process WHERE Name = 'yalcsb.exe' " & _
        "OR Name = 'yalcsb_themes.exe' OR Name = 'yalcsb_cloud.exe' OR Name = 'yalcsbc.exe'")
    IsRunning = found.Count > 0
End Function

Sub Fail(message)
    MsgBox message, vbCritical, "YALCSB build"
    WScript.Quit 1
End Sub
