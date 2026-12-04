Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
shell.Run """C:\Users\MSI\AppData\Local\Python\pythoncore-3.14-64\pythonw.exe"" """ & folder & "\app.py""", 0, False
