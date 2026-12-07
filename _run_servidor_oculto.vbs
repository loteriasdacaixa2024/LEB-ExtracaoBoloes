Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "D:\Loterias\LAPDSO-AnalisePorPosicaoDiaDeSorte"
sh.Run """D:\Loterias\LAPDSO-AnalisePorPosicaoDiaDeSorte\LAPDSO_venv\Scripts\python.exe"" -u ""D:\Loterias\LAPDSO-AnalisePorPosicaoDiaDeSorte\LAPDSO.py""", 0, False
